"""WebSocket stream lifecycle: bounded queue, backpressure, timeouts, cleanup."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass

from fastapi import WebSocket, WebSocketDisconnect

from realtime.audio_stream import StreamInputError


@dataclass
class StreamConfig:
    max_queue: int = 8
    idle_timeout_seconds: int = 60
    max_messages: int = 3600
    max_message_bytes: int = 1_500_000


class _SendGate:
    """Serialize concurrent sends from the receiver (notices) and the worker."""

    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self.lock = asyncio.Lock()
        self.closed = False

    async def send(self, payload: dict) -> bool:
        if self.closed:
            return False
        async with self.lock:
            try:
                await self.websocket.send_json(payload)
                return True
            except (WebSocketDisconnect, RuntimeError, ConnectionError):
                self.closed = True
                return False


async def serve_stream(websocket: WebSocket, mode: str, processor, config: StreamConfig) -> dict:
    """Serve an already authenticated and consented WebSocket connection."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=max(1, config.max_queue))
    gate = _SendGate(websocket)
    stats = {"mode": mode, "processed": 0, "dropped": 0, "received_messages": 0, "errors": 0, "started_at": time.monotonic()}
    started = time.monotonic()

    await gate.send(
        {
            "type": "ready",
            "provisional": True,
            "message": "Live analysis active. No recording or retention is enabled.",
            "consent_recorded": True,
            "limits": {
                "queue_size": config.max_queue,
                "idle_timeout_seconds": config.idle_timeout_seconds,
                "max_messages": config.max_messages,
            },
            **processor.ready_info(),
        }
    )

    async def worker() -> None:
        while True:
            item = await queue.get()
            try:
                if item is None:
                    return
                message, fallback_ms, dropped_at_enqueue = item
                try:
                    result = await asyncio.to_thread(processor.process, message, fallback_ms, dropped_at_enqueue)
                    result["backpressure_dropped"] = stats["dropped"]
                    stats["processed"] += 1
                    ok = await gate.send(result)
                    if not ok:
                        return
                except StreamInputError as exc:
                    stats["errors"] += 1
                    await gate.send({"type": "error", "code": "INVALID_INPUT", "message": str(exc)})
                except Exception:  # noqa: BLE001
                    stats["errors"] += 1
                    await gate.send({"type": "error", "code": "INFERENCE_ERROR", "message": "The stream item could not be processed."})
            finally:
                queue.task_done()

    worker_task = asyncio.create_task(worker())
    expected = "audio" if mode == "audio" else "video_frame"
    worker_graceful = False
    try:
        while True:
            try:
                event = await asyncio.wait_for(websocket.receive(), timeout=config.idle_timeout_seconds)
            except asyncio.TimeoutError:
                await gate.send({"type": "closed", "code": "IDLE_TIMEOUT", "message": "Connection closed after inactivity."})
                try:
                    await websocket.close(code=1001)
                except RuntimeError:
                    pass
                break
            except WebSocketDisconnect:
                break

            if event.get("type") == "websocket.disconnect":
                break
            if event.get("type") != "websocket.receive":
                continue
            raw_text = event.get("text")
            raw_bytes = event.get("bytes")
            if raw_bytes is not None and raw_text is None:
                await gate.send({"type": "error", "code": "BAD_MESSAGE", "message": "Stream messages must be JSON text frames."})
                continue
            text = raw_text or ""
            if len(text.encode("utf-8", errors="ignore")) > config.max_message_bytes:
                await gate.send({"type": "error", "code": "MESSAGE_TOO_LARGE", "message": "Stream message exceeds the size limit."})
                try:
                    await websocket.close(code=1009)
                except RuntimeError:
                    pass
                break
            stats["received_messages"] += 1
            if stats["received_messages"] > config.max_messages:
                await gate.send({"type": "closed", "code": "MESSAGE_LIMIT", "message": "Per-connection message limit reached. Reconnect to continue."})
                try:
                    await websocket.close(code=1008)
                except RuntimeError:
                    pass
                break
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                await gate.send({"type": "error", "code": "BAD_JSON", "message": "Message must be valid JSON."})
                continue
            if not isinstance(message, dict):
                await gate.send({"type": "error", "code": "BAD_MESSAGE", "message": "Message must be a JSON object."})
                continue
            msg_type = message.get("type")
            if msg_type == "stop":
                worker_graceful = True
                break
            if msg_type != expected:
                await gate.send(
                    {
                        "type": "error",
                        "code": "BAD_MESSAGE_TYPE",
                        "message": f"Expected type '{expected}' for this stream.",
                    }
                )
                continue
            fallback_ms = int((time.monotonic() - started) * 1000)
            try:
                queue.put_nowait((message, fallback_ms, stats["dropped"]))
            except asyncio.QueueFull:
                stats["dropped"] += 1
                # Backpressure: discard the oldest queued item for this stream.
                try:
                    queue.get_nowait()
                    queue.task_done()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait((message, fallback_ms, stats["dropped"]))
                except asyncio.QueueFull:
                    pass
                await gate.send(
                    {
                        "type": "backpressure",
                        "dropped": stats["dropped"],
                        "message": "Analysis is slower than incoming frames. The oldest queued item was dropped.",
                    }
                )
    finally:
        if worker_graceful:
            try:
                await asyncio.wait_for(queue.put(None), timeout=5.0)
                await asyncio.wait_for(worker_task, timeout=10.0)
            except (asyncio.TimeoutError, asyncio.QueueFull, RuntimeError):
                worker_task.cancel()
        else:
            worker_task.cancel()
        try:
            await worker_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        gate.closed = True
        try:
            await websocket.close(code=1000)
        except Exception:  # noqa: BLE001
            pass
        stats["duration_ms"] = round((time.monotonic() - started) * 1000.0, 2)
        stats["started_at"] = None
    return stats

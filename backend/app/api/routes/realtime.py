"""Authenticated real-time WebSocket endpoints for audio and video.

Authentication uses the access token in the first 'start' JSON message (never a
URL query parameter). Explicit consent is required before any stream data is
accepted. Live media is processed in memory and is not stored.
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.core.security import TokenError, decode_token
from app.database.session import SessionLocal
from app.models.entities import User
from app.services.audit import write_audit
from app.services.job_processor import (
    audio_architecture_for,
    get_audio_detector,
    get_inference_runtime,
    get_video_detector,
    video_architecture_for,
)
from ml.shared.inference.common import ModelNotAvailable

# The stream processors are imported inside the handlers. Their audio and video
# modules load SciPy and OpenCV, which a small instance must not hold at rest.

logger = logging.getLogger("app.realtime")
router = APIRouter(prefix="/realtime", tags=["realtime"])

ALLOWED_STREAM_ROLES = {"ADMIN", "ANALYST"}


def _authenticate_ws_token(token: str) -> dict | None:
    db = SessionLocal()
    try:
        try:
            claims = decode_token(token, expected_type="access")
        except TokenError:
            return None
        try:
            user_id = int(claims.get("sub", "0"))
        except (TypeError, ValueError):
            return None
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        if int(claims.get("tv", -1)) != int(user.token_version):
            return None
        role = user.role.name if user.role else ""
        if claims.get("role") != role:
            return None
        return {"id": user.id, "role": role, "email": user.email}
    finally:
        db.close()


async def _reject(websocket: WebSocket, code: int, message: str, error_code: str) -> None:
    try:
        await websocket.send_json({"type": "error", "code": error_code, "message": message})
    except Exception:
        pass
    try:
        await websocket.close(code=code)
    except Exception:
        pass


async def _handshake(websocket: WebSocket, mode: str) -> dict | None:
    try:
        await websocket.accept()
    except Exception:
        return None
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=10.0)
    except asyncio.TimeoutError:
        await _reject(websocket, 4400, "Start message timed out.", "HANDSHAKE_TIMEOUT")
        return None
    except (WebSocketDisconnect, Exception):  # noqa: BLE001
        return None
    if not isinstance(first, dict) or first.get("type") != "start":
        await _reject(websocket, 4400, "The first message must be a JSON start message.", "BAD_HANDSHAKE")
        return None
    requested_mode = str(first.get("mode", mode)).lower()
    if requested_mode != mode:
        await _reject(websocket, 4400, f"This endpoint only supports mode '{mode}'.", "MODE_MISMATCH")
        return None
    if first.get("consent") is not True:
        await _reject(websocket, 4403, "Explicit consent is required before live analysis starts.", "CONSENT_REQUIRED")
        return None
    token = first.get("token")
    if not isinstance(token, str) or not token:
        await _reject(websocket, 4401, "A valid access token is required in the start message.", "AUTH_REQUIRED")
        return None
    user = await asyncio.to_thread(_authenticate_ws_token, token)
    if user is None:
        await _reject(websocket, 4401, "Invalid, expired or revoked access token.", "AUTH_FAILED")
        return None
    if user["role"] not in ALLOWED_STREAM_ROLES:
        await _reject(websocket, 4403, "Your role is read-only and cannot start live analysis.", "FORBIDDEN_ROLE")
        return None
    return user


def _record_stream_audit(user_id: int, mode: str, stats: dict) -> None:
    db = SessionLocal()
    try:
        write_audit(
            db,
            f"realtime.{mode}_session",
            "realtime_stream",
            None,
            user_id,
            {
                "mode": mode,
                "consent": True,
                "processed_items": stats.get("processed", 0),
                "dropped_items": stats.get("dropped", 0),
                "errors": stats.get("errors", 0),
                "duration_ms": stats.get("duration_ms"),
                "stored": False,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not write realtime audit event")
    finally:
        db.close()


def _stream_config():
    from realtime.stream_manager import StreamConfig

    return StreamConfig(
        max_queue=settings.WS_MAX_QUEUE,
        idle_timeout_seconds=settings.WS_IDLE_TIMEOUT_SECONDS,
        max_messages=settings.WS_MAX_MESSAGES,
        max_message_bytes=settings.WS_MAX_MESSAGE_BYTES,
    )


@router.websocket("/audio")
async def realtime_audio(websocket: WebSocket):
    user = await _handshake(websocket, "audio")
    if user is None:
        return
    from realtime.audio_stream import AudioStreamProcessor
    from realtime.stream_manager import serve_stream

    try:
        runtime = get_inference_runtime()
        detector = await asyncio.to_thread(get_audio_detector, audio_architecture_for(runtime), runtime)
    except (ModelNotAvailable, Exception) as exc:  # noqa: BLE001
        logger.error("Audio detector unavailable for realtime: %s", exc)
        await _reject(websocket, 1011, "Audio model is not available on the server.", "MODEL_UNAVAILABLE")
        return
    processor = AudioStreamProcessor(detector, margin=settings.REALTIME_PROVISIONAL_MARGIN)
    stats: dict = {}
    try:
        stats = await serve_stream(websocket, "audio", processor, _stream_config())
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("Realtime audio stream failed")
    finally:
        if stats:
            await asyncio.to_thread(_record_stream_audit, user["id"], "audio", stats)


@router.websocket("/video")
async def realtime_video(websocket: WebSocket):
    user = await _handshake(websocket, "video")
    if user is None:
        return
    from realtime.stream_manager import serve_stream
    from realtime.video_stream import VideoStreamProcessor

    try:
        runtime = get_inference_runtime()
        detector = await asyncio.to_thread(get_video_detector, video_architecture_for(runtime), runtime)
    except (ModelNotAvailable, Exception) as exc:  # noqa: BLE001
        logger.error("Video detector unavailable for realtime: %s", exc)
        await _reject(websocket, 1011, "Video model is not available on the server.", "MODEL_UNAVAILABLE")
        return
    processor = VideoStreamProcessor(
        detector,
        min_frames=settings.REALTIME_VIDEO_MIN_FRAMES,
        max_history=settings.REALTIME_VIDEO_MAX_HISTORY,
        margin=settings.REALTIME_PROVISIONAL_MARGIN,
    )
    stats: dict = {}
    try:
        stats = await serve_stream(websocket, "video", processor, _stream_config())
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("Realtime video stream failed")
    finally:
        if stats:
            await asyncio.to_thread(_record_stream_audit, user["id"], "video", stats)

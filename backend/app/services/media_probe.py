"""Media probing in a short-lived child process.

Reading duration and format loads OpenCV and SoundFile. Those libraries hold a
large native footprint for the life of the process. This module runs the probe
in a child process that exits, so the web process stays small.
"""
from __future__ import annotations

import multiprocessing
from pathlib import Path
from typing import Any

PROBE_TIMEOUT_SECONDS = 120


def _probe_child(conn, path: str, media_type: str, max_audio: float, max_video: float) -> None:
    try:
        from ml.audio.preprocessing.audio_io import decode_audio
        from ml.video.preprocessing.video_io import probe_video

        if media_type == "AUDIO":
            decoded = decode_audio(path, target_sr=16_000, max_duration_seconds=max_audio, ffmpeg_timeout_seconds=30.0)
            payload = {
                "duration_seconds": decoded.duration_seconds,
                "sample_rate": decoded.original_sample_rate,
                "channels": decoded.original_channels,
            }
        else:
            meta = probe_video(path, max_duration_seconds=max_video)
            payload = {
                "duration_seconds": meta.duration_seconds,
                "width": meta.width,
                "height": meta.height,
                "fps": meta.fps,
                "frame_count": meta.frame_count,
            }
        conn.send({"ok": True, "payload": payload})
    except Exception as exc:  # noqa: BLE001 - the message is validated before use
        try:
            conn.send({"ok": False, "error": str(exc) or exc.__class__.__name__})
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def probe_media(
    path: str | Path,
    media_type: str,
    max_audio_seconds: float,
    max_video_seconds: float,
    timeout_seconds: float = PROBE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Return media metadata. Raises ValueError with the child's message on bad input."""
    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_probe_child,
        args=(child_conn, str(path), media_type, float(max_audio_seconds), float(max_video_seconds)),
        name="media-probe",
        daemon=False,
    )
    proc.start()
    child_conn.close()
    try:
        if not parent_conn.poll(timeout_seconds):
            raise ValueError("Media inspection timed out")
        message = parent_conn.recv()
    except EOFError as exc:
        raise ValueError("Media inspection failed") from exc
    finally:
        parent_conn.close()
        proc.join(timeout=10)
        if proc.is_alive():
            proc.terminate()
    if not message.get("ok"):
        raise ValueError(message.get("error") or "Media inspection failed")
    return message["payload"]

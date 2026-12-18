"""Video metadata probing and timestamp-preserving frame sampling."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


class VideoDecodeError(ValueError):
    """The file could not be opened or decoded as video."""


@dataclass
class VideoMetadata:
    duration_seconds: float
    fps: float
    frame_count: int
    width: int
    height: int


def probe_video(path: str | Path, max_duration_seconds: float = 120.0) -> VideoMetadata:
    path = Path(path)
    if not path.is_file():
        raise VideoDecodeError("Video file does not exist")
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise VideoDecodeError("Unsupported or corrupt video container")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    finally:
        cap.release()
    if fps <= 0 or fps > 240:
        raise VideoDecodeError("Video has an invalid frame rate")
    if width <= 0 or height <= 0 or width > 8192 or height > 8192:
        raise VideoDecodeError("Video has invalid dimensions")
    if frame_count <= 0:
        raise VideoDecodeError("Video has no decodable frames")
    duration = frame_count / fps
    if duration <= 0:
        raise VideoDecodeError("Video has zero duration")
    if duration > max_duration_seconds + 0.05:
        raise VideoDecodeError("Video exceeds the configured duration limit")
    return VideoMetadata(
        duration_seconds=round(duration, 4),
        fps=round(fps, 3),
        frame_count=frame_count,
        width=width,
        height=height,
    )


def sample_frames(
    path: str | Path,
    meta: VideoMetadata,
    interval_seconds: float = 0.5,
    max_frames: int = 60,
) -> tuple[list[dict], float]:
    """Sample frames at original timestamps.

    Returns ([(timestamp_seconds, frame_bgr, frame_index)], effective_interval).
    If the requested interval would produce more than max_frames, the interval
    is increased and the effective value is returned. Original timestamps are
    always frame_index / fps, never synthetic indices.
    """
    if interval_seconds <= 0 or max_frames <= 0:
        raise ValueError("Sampling interval and max_frames must be positive")
    effective = float(interval_seconds)
    max_possible = max(1, int(meta.duration_seconds / effective) + 1)
    if max_possible > max_frames:
        effective = meta.duration_seconds / max_frames

    target_indices: set[int] = set()
    t = 0.0
    while t < meta.duration_seconds - 0.5 / meta.fps and len(target_indices) < max_frames:
        idx = min(meta.frame_count - 1, int(round(t * meta.fps)))
        target_indices.add(idx)
        t += effective
    if not target_indices:
        target_indices.add(0)
    ordered = sorted(target_indices)
    last_needed = ordered[-1]

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoDecodeError("Video could not be opened for frame sampling")
    results: list[dict] = []
    try:
        idx = 0
        wanted = set(ordered)
        while idx <= last_needed:
            ok, frame = cap.read()
            if not ok:
                break
            if idx in wanted:
                results.append(
                    {
                        "timestamp_seconds": round(idx / meta.fps, 4),
                        "frame_index": idx,
                        "frame": frame,
                    }
                )
            idx += 1
    finally:
        cap.release()
    if not results:
        raise VideoDecodeError("No frames could be decoded from the video")
    return results, round(effective, 4)

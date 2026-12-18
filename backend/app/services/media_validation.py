"""File-signature and filename validation for untrusted uploads."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

AUDIO_EXTENSIONS = {"wav", "flac", "mp3", "m4a"}
VIDEO_EXTENSIONS = {"mp4", "mov", "avi"}

CONTENT_TYPES = {
    "wav": "audio/wav",
    "flac": "audio/flac",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "avi": "video/x-msvideo",
}


class MediaValidationError(ValueError):
    pass


def sanitize_filename(raw: str | None) -> tuple[str, str]:
    """Return (display_name, extension). Never uses the original path for storage."""
    name = unicodedata.normalize("NFKC", raw or "upload")
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().strip(".")
    if not name:
        name = "upload"
    if len(name) > 200:
        stem = Path(name).stem[:180]
        name = stem + Path(name).suffix[:20]
    suffix = Path(name).suffix.lower().lstrip(".")
    if not suffix:
        raise MediaValidationError("File extension is required")
    if not re.fullmatch(r"[a-z0-9]{1,8}", suffix):
        raise MediaValidationError("File extension is not allowed")
    return name, suffix


def declared_media_type(media_type: str) -> str:
    mt = (media_type or "").strip().upper()
    if mt not in ("AUDIO", "VIDEO"):
        raise MediaValidationError("media_type must be AUDIO or VIDEO")
    return mt


def validate_extension(media_type: str, extension: str) -> None:
    allowed = AUDIO_EXTENSIONS if media_type == "AUDIO" else VIDEO_EXTENSIONS
    if extension not in allowed:
        raise MediaValidationError(
            f"Unsupported .{extension} file for {media_type}. Allowed: {', '.join(sorted(allowed))}."
        )


def validate_signature(header: bytes, media_type: str, extension: str) -> str:
    """Check magic bytes against the declared type and extension.

    Returns a short format label. Raises MediaValidationError on mismatch.
    """
    validate_extension(media_type, extension)
    if len(header) < 12:
        raise MediaValidationError("File is too small to validate")
    if media_type == "AUDIO":
        if extension == "wav":
            if header[:4] == b"RIFF" and header[8:12] == b"WAVE":
                return "WAV"
            raise MediaValidationError("File content is not a valid WAV container")
        if extension == "flac":
            if header[:4] == b"fLaC":
                return "FLAC"
            raise MediaValidationError("File content is not a valid FLAC stream")
        if extension == "mp3":
            if header[:3] == b"ID3" or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
                return "MP3"
            raise MediaValidationError("File content is not a valid MP3 stream")
        if extension == "m4a":
            if header[4:8] == b"ftyp":
                return "M4A"
            raise MediaValidationError("File content is not a valid M4A/ISO media container")
    if media_type == "VIDEO":
        if extension == "avi":
            if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
                return "AVI"
            raise MediaValidationError("File content is not a valid AVI container")
        if extension in ("mp4", "mov"):
            if header[4:8] == b"ftyp":
                return "MP4/MOV"
            raise MediaValidationError("File content is not a valid MP4/MOV container")
    raise MediaValidationError("Unsupported media type or extension")


def safe_display_name(raw: str | None) -> str:
    name, _ = sanitize_filename(raw)
    return name

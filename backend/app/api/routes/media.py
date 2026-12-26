"""Private media upload, metadata, signed access and deletion."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, get_current_user, require_analyst
from app.core.config import settings
from app.core.net import client_ip
from app.core.security import TokenError, decode_file_token, decode_token
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import AnalysisJob, MediaFile, User
from app.security.rate_limit import enforce_rate_limit
from app.services.audit import write_audit
from app.services.media_validation import (
    CONTENT_TYPES,
    MediaValidationError,
    declared_media_type,
    sanitize_filename,
    validate_extension,
    validate_signature,
)
from app.services.result_serializer import serialize_media
from app.services.storage import FileTooLarge, StorageError, StorageFull, get_storage

router = APIRouter(prefix="/media", tags=["media"])


def _owned_media(db: DBSession, user: User, media_id: int) -> MediaFile:
    media = db.get(MediaFile, media_id)
    if media is None or media.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    return media


def _cleanup_media_files(db: DBSession, media: MediaFile) -> None:
    storage = get_storage()
    jobs = db.execute(select(AnalysisJob).where(AnalysisJob.media_id == media.id)).scalars().all()
    for job in jobs:
        storage.delete_evidence_dir(job.job_id, db)
    storage.delete_file(media.storage_path, db)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
def upload_media(
    request: Request,
    media_type: str = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(require_analyst),
    db: DBSession = Depends(get_db),
):
    from app.services.media_probe import probe_media

    enforce_rate_limit(request, "upload")
    storage = get_storage()
    stored = None
    try:
        mt = declared_media_type(media_type)
        display_name, ext = sanitize_filename(file.filename)
        validate_extension(mt, ext)
        header = file.file.read(64)
        if not header:
            raise MediaValidationError("Uploaded file is empty")
        validate_signature(header, mt, ext)
        file.file.seek(0)
        max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
        stored = storage.save_stream(file.file, ext, max_bytes)
        stored_path = storage.resolve(stored.relative_path)

        # Probing runs in a child process: the API process must not hold the
        # codec libraries in memory on a small instance.
        info = probe_media(
            stored_path,
            mt,
            max_audio_seconds=float(settings.MAX_AUDIO_DURATION_SECONDS),
            max_video_seconds=float(settings.MAX_VIDEO_DURATION_SECONDS),
        )
        duration = info.get("duration_seconds")
        sample_rate = info.get("sample_rate")
        channels = info.get("channels")
        width = info.get("width")
        height = info.get("height")
        fps = info.get("fps")
        frame_count = info.get("frame_count")

        media = MediaFile(
            owner_id=user.id,
            media_type=mt,
            original_filename=display_name,
            stored_name=stored.stored_name,
            storage_path=stored.relative_path,
            content_type=CONTENT_TYPES[ext],
            extension=ext,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            duration_seconds=duration,
            sample_rate=sample_rate,
            channels=channels,
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            expires_at=utcnow() + timedelta(days=settings.MEDIA_RETENTION_DAYS),
        )
        db.add(media)
        db.flush()
        ip, ua = client_meta(request)
        write_audit(
            db,
            "media.uploaded",
            "media_file",
            media.id,
            user.id,
            {"media_type": mt, "extension": ext, "size_bytes": stored.size_bytes, "sha256": stored.sha256, "original_filename": display_name},
            ip,
            ua,
        )
        db.commit()
        db.refresh(media)
        return serialize_media(media)
    except FileTooLarge as exc:
        if stored is not None:
            storage.delete_file(stored.relative_path)
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Upload exceeds the configured size limit") from exc
    except StorageFull as exc:
        if stored is not None:
            storage.delete_file(stored.relative_path)
        raise HTTPException(status_code=507, detail=str(exc)) from exc
    except (MediaValidationError, StorageError, ValueError) as exc:
        if stored is not None:
            storage.delete_file(stored.relative_path)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception:
        if stored is not None:
            storage.delete_file(stored.relative_path)
        raise
    finally:
        file.file.close()


@router.get("")
def list_media(limit: int = 50, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    limit = max(1, min(limit, 200))
    items = db.execute(
        select(MediaFile).where(MediaFile.owner_id == user.id).order_by(MediaFile.id.desc()).limit(limit)
    ).scalars().all()
    return {"items": [serialize_media(m) for m in items], "count": len(items), "retention_days": settings.MEDIA_RETENTION_DAYS}


@router.get("/{media_id}")
def get_media(media_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    media = _owned_media(db, user, media_id)
    return serialize_media(media)


@router.get("/{media_id}/content")
def get_media_content(media_id: int, request: Request, token: str | None = None, db: DBSession = Depends(get_db)):
    """Private content endpoint. Needs a short-lived signed token or a Bearer token."""
    owner_id: int | None = None
    if token:
        try:
            claims = decode_file_token(token, "media", media_id)
            owner_id = int(claims["uid"])
        except (TokenError, KeyError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Media link is invalid or expired") from exc
    else:
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A signed link or Bearer token is required")
        try:
            claims = decode_token(auth_header.split(" ", 1)[1].strip(), expected_type="access")
            owner_id = int(claims.get("sub", 0))
            user = db.get(User, owner_id)
            if user is None or not user.is_active or int(claims.get("tv", -1)) != int(user.token_version):
                raise TokenError("Session revoked")
        except (TokenError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token") from exc
    media = db.get(MediaFile, media_id)
    if media is None or owner_id is None or media.owner_id != owner_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    if not media.storage_path:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="The uploaded file was deleted after analysis. The result stays available.",
        )
    storage = get_storage()
    try:
        path = storage.path_for_read(media.storage_path)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media content is unavailable") from exc
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media content is unavailable")
    ip = client_ip(request)
    write_audit(db, "media.accessed", "media_file", media.id, media.owner_id, {"signed_link": bool(token)}, ip, request.headers.get("user-agent"))
    db.commit()
    return FileResponse(path, media_type=media.content_type, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.delete("/{media_id}")
def delete_media(media_id: int, request: Request, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    media = _owned_media(db, user, media_id)
    active_jobs = db.execute(
        select(AnalysisJob).where(AnalysisJob.media_id == media.id, AnalysisJob.status.in_(("QUEUED", "RUNNING")))
    ).scalars().all()
    if active_jobs:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Media has a queued or running analysis job")
    ip, ua = client_meta(request)
    write_audit(db, "media.deleted", "media_file", media.id, user.id, {"media_type": media.media_type, "original_filename": media.original_filename}, ip, ua)
    _cleanup_media_files(db, media)
    db.delete(media)
    db.commit()
    return {"message": "Media and derived results were deleted.", "media_id": media_id}

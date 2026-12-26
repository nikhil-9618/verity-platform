"""Evidence explorer listing and private artifact access."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.api.deps import get_current_user
from app.core.net import client_ip
from app.core.security import TokenError, decode_file_token
from app.database.session import get_db
from app.models.entities import AnalysisJob, EvidenceItem, User
from app.services.audit import write_audit
from app.services.result_serializer import serialize_evidence
from app.services.storage import StorageError, get_storage

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.get("")
def list_evidence(
    job_id: int | None = None,
    media_type: str | None = None,
    type: str | None = None,
    limit: int = 100,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    limit = max(1, min(limit, 300))
    stmt = select(EvidenceItem).where(EvidenceItem.owner_id == user.id)
    if job_id is not None:
        job = db.get(AnalysisJob, job_id)
        if job is None or job.owner_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis job not found")
        stmt = stmt.where(EvidenceItem.job_id == job_id)
    if media_type:
        stmt = stmt.where(EvidenceItem.media_type == media_type.strip().upper())
    if type:
        stmt = stmt.where(EvidenceItem.type == type.strip().upper())
    items = db.execute(stmt.order_by(EvidenceItem.id.desc()).limit(limit)).scalars().all()
    return {"items": [serialize_evidence(i) for i in items], "count": len(items)}


@router.get("/{evidence_id}/content")
def get_evidence_content(evidence_id: int, request: Request, token: str | None = None, db: DBSession = Depends(get_db)):
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A signed evidence link is required")
    try:
        claims = decode_file_token(token, "evidence", evidence_id)
        owner_id = int(claims["uid"])
    except (TokenError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Evidence link is invalid or expired") from exc
    item = db.get(EvidenceItem, evidence_id)
    if item is None or item.owner_id != owner_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    if not item.artifact_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This evidence item has no artifact")
    storage = get_storage()
    try:
        path = storage.path_for_read(item.artifact_path)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence artifact is unavailable") from exc
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence artifact is unavailable")
    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    ip = client_ip(request)
    write_audit(db, "evidence.accessed", "evidence_item", item.id, item.owner_id, {"job_id": item.job_id}, ip, request.headers.get("user-agent") if request else None)
    db.commit()
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

"""Communication and identity verification routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.api.deps import client_meta, get_current_user, require_analyst
from app.core.timeutil import iso
from app.database.session import get_db
from app.models.entities import TrustedIdentity, User, VerificationSession
from app.schemas.account import ChallengeDeliveryRequest
from app.schemas.verification import TrustedIdentityCreate, VerificationEventRequest, VerificationSessionCreate
from app.security.rate_limit import enforce_rate_limit
from app.services.audit import write_audit
from app.services.verification_service import (
    VerificationError,
    confirm_callback,
    confirm_challenge,
    confirm_registered_identity,
    create_session,
    deliver_challenge,
    expire_if_needed,
    register_identity,
    serialize_identity,
    session_detail,
)

router = APIRouter(prefix="/verification", tags=["verification"])


def _owned_session(db: DBSession, user: User, session_id: int) -> VerificationSession:
    session = db.get(VerificationSession, session_id)
    if session is None or session.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification session not found")
    return session


def _session_summary(session: VerificationSession) -> dict:
    return {
        "id": session.id,
        "session_id": session.session_id,
        "claimed_identity": session.claimed_identity,
        "channel": session.channel,
        "verification_method": session.verification_method,
        "status": session.status,
        "request_indicators": list(session.request_indicators or []),
        "created_at": iso(session.created_at),
        "expires_at": iso(session.expires_at),
        "verified_at": iso(session.verified_at),
        "report_id": next((r.report_id for r in session.reports), None),
    }


@router.post("/identities", status_code=status.HTTP_201_CREATED)
def create_identity(payload: TrustedIdentityCreate, request: Request, user: User = Depends(require_analyst), db: DBSession = Depends(get_db)):
    enforce_rate_limit(request, "verification")
    ip, ua = client_meta(request)
    try:
        identity, enrollment_code = register_identity(db, user.id, payload.kind, payload.label, payload.identifier, ip, ua)
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {
        "identity": identity,
        "enrollment_code": enrollment_code,
        "enrollment_notice": (
            "Store this enrollment code securely. It is shown once and is required to confirm requests as this registered identity."
            if enrollment_code
            else "Trusted contact saved. Use its previously verified phone number for trusted callbacks."
        ),
    }


@router.get("/identities")
def list_identities(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    rows = db.execute(
        select(TrustedIdentity).where(TrustedIdentity.owner_id == user.id).order_by(TrustedIdentity.id.desc())
    ).scalars().all()
    return {"items": [serialize_identity(i) for i in rows], "count": len(rows)}


@router.delete("/identities/{identity_id}")
def delete_identity(identity_id: int, request: Request, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    identity = db.get(TrustedIdentity, identity_id)
    if identity is None or identity.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trusted identity not found")
    pending = db.execute(
        select(VerificationSession).where(
            VerificationSession.trusted_identity_id == identity.id,
            VerificationSession.status == "PENDING",
        )
    ).scalars().all()
    if pending:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Resolve pending verification sessions before deleting this trusted identity")
    ip, ua = client_meta(request)
    write_audit(db, "verification.identity_deleted", "trusted_identity", identity.id, user.id, {"kind": identity.kind}, ip, ua)
    db.delete(identity)
    db.commit()
    return {"message": "Trusted identity deleted.", "id": identity_id}


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_verification_session(payload: VerificationSessionCreate, request: Request, user: User = Depends(require_analyst), db: DBSession = Depends(get_db)):
    enforce_rate_limit(request, "verification")
    ip, ua = client_meta(request)
    try:
        session, manual_code, delivery = create_session(
            db,
            user.id,
            claimed_identity=payload.claimed_identity,
            channel=payload.channel,
            request_text=payload.request_text,
            verification_method=payload.verification_method,
            trusted_identity_id=payload.trusted_identity_id,
            audio_job_id=payload.audio_job_id,
            video_job_id=payload.video_job_id,
            challenge_delivery=getattr(payload, "challenge_delivery", "MANUAL") or "MANUAL",
            ip=ip,
            ua=ua,
        )
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return session_detail(db, session, manual_code=manual_code, delivery=delivery)


@router.post("/{session_id}/deliver-challenge")
def deliver_session_challenge(
    session_id: int,
    payload: ChallengeDeliveryRequest,
    request: Request,
    user: User = Depends(require_analyst),
    db: DBSession = Depends(get_db),
):
    enforce_rate_limit(request, "challenge_delivery", 10)
    session = _owned_session(db, user, session_id)
    channel = (payload.channel or "EMAIL").strip().upper()
    if channel != "EMAIL":
        raise HTTPException(status_code=422, detail="Only EMAIL delivery is supported. Use the manual challenge for other channels.")
    ip, ua = client_meta(request)
    try:
        deliver_challenge(db, session, user.id, ip, ua)
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.refresh(session)
    return session_detail(db, session)


@router.get("/sessions")
def list_sessions(
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    rows = db.execute(
        select(VerificationSession).where(VerificationSession.owner_id == user.id).order_by(VerificationSession.id.desc()).limit(limit)
    ).scalars().all()
    for session in rows:
        if session.status == "PENDING":
            expire_if_needed(db, session)
    return {"items": [_session_summary(s) for s in rows], "count": len(rows)}


@router.get("/{session_id}")
def get_session(session_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    session = _owned_session(db, user, session_id)
    expire_if_needed(db, session)
    return session_detail(db, session)


@router.post("/{session_id}/events")
def record_verification_event(session_id: int, payload: VerificationEventRequest, request: Request, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    enforce_rate_limit(request, "verification")
    session = _owned_session(db, user, session_id)
    ip, _ua = client_meta(request)
    event_type = (payload.event_type or "").strip().upper()
    try:
        if event_type == "CONFIRM_CHALLENGE":
            confirm_challenge(db, session, payload.code or "", user.id, ip)
        elif event_type == "CONFIRM_CALLBACK":
            confirm_callback(db, session, payload.reference or "", payload.outcome or "", payload.attested is True, user.id, ip)
        elif event_type == "CONFIRM_REGISTERED_IDENTITY":
            confirm_registered_identity(db, session, payload.enrollment_code or "", user.id, ip)
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unsupported event_type. Use CONFIRM_CHALLENGE, CONFIRM_CALLBACK or CONFIRM_REGISTERED_IDENTITY.",
            )
    except VerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    db.refresh(session)
    return session_detail(db, session)

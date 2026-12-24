"""Communication verification workflow and independent session presentation."""
from __future__ import annotations

import hmac
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.core.security import (
    hash_one_time_code,
    mask_email,
    new_callback_reference,
    new_challenge_code,
    new_enrollment_code,
    new_salt,
    verify_one_time_code,
)
from app.services.mailer import PURPOSE_CHALLENGE, EmailMessage, challenge_email, deliver
from app.core.timeutil import in_seconds, iso, utcnow
from app.models.entities import (
    AnalysisJob,
    Report,
    TrustedIdentity,
    VerificationEvent,
    VerificationSession,
)
from app.services.audit import write_audit
from app.services.communication_rules import (
    VERIFICATION_LIMITATIONS,
    assess_request,
    recommended_actions,
)

CHANNELS = ("VOICE_MESSAGE", "VIDEO_CALL", "PHONE_CALL", "TEXT_MESSAGE", "EMAIL", "OTHER")
METHODS = ("TRUSTED_CALLBACK", "CHALLENGE_RESPONSE", "REGISTERED_IDENTITY")
METHOD_LABELS = {
    "TRUSTED_CALLBACK": "Trusted callback to a previously registered number",
    "CHALLENGE_RESPONSE": "Challenge-response through an independently trusted channel",
    "REGISTERED_IDENTITY": "Registered identity account or enrollment code",
}
CALLBACK_OUTCOMES = ("confirmed", "no_answer", "identity_mismatch", "declined")


class VerificationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def serialize_identity(identity: TrustedIdentity) -> dict:
    return {
        "id": identity.id,
        "kind": identity.kind,
        "label": identity.label,
        "identifier": identity.identifier,
        "is_active": identity.is_active,
        "has_enrollment_secret": bool(identity.enrollment_hash),
        "created_at": iso(identity.created_at),
    }


def register_identity(db: DBSession, owner_id: int, kind: str, label: str, identifier: str, ip: str | None = None, ua: str | None = None) -> tuple[dict, str | None]:
    kind = kind.strip().upper()
    if kind not in ("TRUSTED_CONTACT", "REGISTERED_IDENTITY"):
        raise VerificationError("kind must be TRUSTED_CONTACT or REGISTERED_IDENTITY", 422)
    label = label.strip()
    identifier = identifier.strip()
    if not label or len(label) > 120:
        raise VerificationError("label is required and must be at most 120 characters", 422)
    if not identifier or len(identifier) > 255:
        raise VerificationError("identifier is required and must be at most 255 characters", 422)
    enrollment_code: str | None = None
    salt: str | None = None
    code_hash: str | None = None
    if kind == "REGISTERED_IDENTITY":
        enrollment_code = new_enrollment_code()
        salt = new_salt()
        code_hash = hash_one_time_code(enrollment_code, salt)
    identity = TrustedIdentity(
        owner_id=owner_id,
        kind=kind,
        label=label,
        identifier=identifier,
        enrollment_salt=salt,
        enrollment_hash=code_hash,
        is_active=True,
    )
    db.add(identity)
    db.flush()
    write_audit(
        db,
        "verification.identity_registered",
        "trusted_identity",
        identity.id,
        owner_id,
        {"kind": kind, "label": label},
        ip,
        ua,
    )
    db.commit()
    db.refresh(identity)
    return serialize_identity(identity), enrollment_code


def serialize_event(event: VerificationEvent) -> dict:
    return {
        "id": event.id,
        "event_type": event.event_type,
        "outcome": event.outcome,
        "detail": event.detail,
        "actor_id": event.actor_id,
        "created_at": iso(event.created_at),
    }


def _event(db: DBSession, session: VerificationSession, event_type: str, detail: str, actor_id: int, outcome: str | None = None, ip: str | None = None) -> VerificationEvent:
    event = VerificationEvent(
        session_id=session.id,
        actor_id=actor_id,
        event_type=event_type,
        outcome=outcome,
        detail=detail,
        ip_address=ip,
    )
    db.add(event)
    return event


def _media_finding(db: DBSession, job_id: int | None, expected_type: str, owner_id: int) -> dict[str, Any]:
    """Read one linked media job for presentation. Never merges audio and video."""
    empty = {"classification": "NOT_AVAILABLE", "score": None, "job_id": None, "status": None, "model_status": None}
    if not job_id:
        return empty
    job = db.get(AnalysisJob, job_id)
    if job is None or job.owner_id != owner_id or job.media_type != expected_type:
        return empty
    result = job.audio_result if expected_type == "AUDIO" else job.video_result
    if job.status != "COMPLETED" or result is None:
        return {"classification": "NOT_AVAILABLE", "score": None, "job_id": job.job_id, "status": job.status, "model_status": None}
    return {
        "classification": result.classification,
        "score": result.score,
        "score_is_calibrated_probability": bool(result.score_is_calibrated_probability),
        "job_id": job.job_id,
        "status": job.status,
        "model_status": result.model_status,
        "model_version": result.model_version,
        "architecture": result.architecture,
    }


def _report_id(db: DBSession, session_id: int) -> str | None:
    report = db.execute(select(Report).where(Report.verification_session_id == session_id)).scalar_one_or_none()
    return report.report_id if report else None


def _mask_identifier(value: str) -> str:
    if len(value) <= 4:
        return "****"
    return value[:2] + "*" * max(3, len(value) - 4) + value[-2:]


def _issue_challenge(session: VerificationSession) -> str:
    """Create a fresh challenge and keep only its salted hash."""
    code = new_challenge_code()
    salt = new_salt()
    session.challenge_code = None  # plain text is never stored
    session.challenge_salt = salt
    session.challenge_hash = hash_one_time_code(code, salt)
    return code


def _remaining_minutes(session: VerificationSession) -> int:
    expires = session.expires_at
    if expires is None:
        return 10
    now = utcnow()
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    return max(1, int((expires - now).total_seconds() // 60))


def deliver_challenge(
    db: DBSession,
    session: VerificationSession,
    actor_id: int,
    ip: str | None = None,
    ua: str | None = None,
):
    """Send the challenge to the independently registered contact address.

    The recipient is never taken from the suspicious request text. The value is
    never returned to the operator and only its salted hash is stored.
    """
    if session.verification_method != "CHALLENGE_RESPONSE":
        raise VerificationError("This session does not use challenge-response", 409)
    if expire_if_needed(db, session, ip):
        raise VerificationError("Verification session has expired", 409)
    _require_pending(session)
    identity = session.trusted_identity
    recipient = ((identity.identifier if identity else "") or "").strip()
    if "@" not in recipient:
        raise VerificationError(
            "The trusted contact has no email address. Register a trusted contact with an email address, or use manual delivery.",
            422,
        )
    if session.challenge_delivery_status == "SENT" and session.challenge_delivered_at is not None:
        raise VerificationError("The challenge was already delivered by email. Open a new session to deliver again.", 409)

    code = _issue_challenge(session)
    session.challenge_delivery = "EMAIL"
    masked = mask_email(recipient)
    rendered = challenge_email(session.claimed_identity, code, _remaining_minutes(session), session.session_id)
    result = deliver(
        db,
        EmailMessage(to=recipient, subject=rendered.subject, html=rendered.html, text=rendered.text),
        purpose=PURPOSE_CHALLENGE,
        user_id=session.owner_id,
    )
    session.challenge_delivery_status = result.status
    session.challenge_recipient_masked = masked
    if result.delivered:
        session.challenge_delivered_at = utcnow()
        _event(
            db,
            session,
            "CHALLENGE_DELIVERED",
            f"One-time challenge delivered by email to the trusted contact {masked}.",
            actor_id,
            outcome="PENDING",
            ip=ip,
        )
        write_audit(
            db,
            "communication.challenge_delivered",
            "verification_session",
            session.session_id,
            actor_id,
            {"delivery": "EMAIL", "provider": result.provider, "status": result.status},
            ip,
            ua,
        )
    else:
        # Nothing can be confirmed without a delivered value.
        session.challenge_hash = None
        session.challenge_salt = None
        _event(
            db,
            session,
            "CHALLENGE_DELIVERY_FAILED",
            f"Email delivery to the trusted contact failed ({result.error_code or result.status}). No challenge is active.",
            actor_id,
            outcome="REJECTED",
            ip=ip,
        )
        write_audit(
            db,
            "communication.challenge_delivery_failed",
            "verification_session",
            session.session_id,
            actor_id,
            {"delivery": "EMAIL", "provider": result.provider, "status": result.status, "error_code": result.error_code},
            ip,
            ua,
        )
    db.commit()
    db.refresh(session)
    return result


def session_detail(
    db: DBSession,
    session: VerificationSession,
    *,
    manual_code: str | None = None,
    delivery: Any | None = None,
) -> dict[str, Any]:
    audio = _media_finding(db, session.audio_job_id, "AUDIO", session.owner_id)
    video = _media_finding(db, session.video_job_id, "VIDEO", session.owner_id)
    actions = recommended_actions(
        session.request_indicators or [],
        session.request_text or "",
        session.status,
        audio["classification"],
        video["classification"],
    )
    pending = session.status == "PENDING"
    expires = session.expires_at
    is_expired = pending and expires is not None and utcnow() >= (expires if expires.tzinfo else expires.replace(tzinfo=utcnow().tzinfo))
    challenge = None
    if session.verification_method == "CHALLENGE_RESPONSE" and pending and not is_expired:
        mode = (session.challenge_delivery or "MANUAL").upper()
        if mode == "EMAIL":
            instruction = (
                "The challenge was sent to the trusted contact address. Ask the recipient to read it "
                "and return it through the independent channel you already trust. The challenge value "
                "is never shown here."
            )
        else:
            instruction = (
                "Manual delivery: copy the challenge now and send it through your independently trusted "
                "channel. The value is shown once and is not stored in readable form."
            )
        challenge = {
            "delivery": mode,
            "delivery_status": session.challenge_delivery_status,
            "delivered_to": session.challenge_recipient_masked,
            "delivered_at": iso(session.challenge_delivered_at),
            "expires_at": iso(expires),
            "manual_delivery": mode != "EMAIL",
            "instruction": instruction,
            "proves_identity": False,
        }
        if delivery is not None:
            challenge["delivery_result"] = delivery.public(session.challenge_recipient_masked or "")
        if manual_code and mode == "MANUAL":
            challenge["code"] = manual_code
            challenge["code_notice"] = "Shown once. Only a hash is stored, so this value cannot be shown again."
    callback = None
    if session.verification_method == "TRUSTED_CALLBACK" and pending and not is_expired:
        identity = session.trusted_identity
        callback = {
            "reference": session.callback_reference,
            "registered_identifier_masked": _mask_identifier(identity.identifier) if identity else None,
            "contact_label": identity.label if identity else None,
            "instruction": (
                "Call the previously registered number yourself. Do not call a number supplied in the suspicious message. "
                "Ask for the callback reference, then confirm the outcome here."
            ),
        }
    registered = None
    if session.verification_method == "REGISTERED_IDENTITY" and pending and not is_expired:
        identity = session.trusted_identity
        registered = {
            "registered_identity": identity.label if identity else None,
            "registered_identifier_masked": _mask_identifier(identity.identifier) if identity else None,
            "instruction": (
                "Confirm the request through the registered account or organization and enter the enrollment code "
                "created when that identity was registered. The code is shown only once at registration."
            ),
        }
    return {
        "session_id": session.session_id,
        "id": session.id,
        "status": session.status,
        "identity_status": session.status,
        "claimed_identity": session.claimed_identity,
        "channel": session.channel,
        "request_text": session.request_text or "",
        "verification_method": session.verification_method,
        "verification_method_label": METHOD_LABELS.get(session.verification_method, session.verification_method),
        "trusted_identity": serialize_identity(session.trusted_identity) if session.trusted_identity else None,
        "media_findings": {"audio": audio, "video": video},
        "request_indicators": list(session.request_indicators or []),
        "indicator_details": list(session.indicator_details or []),
        "recommended_action": actions,
        "challenge": challenge,
        "callback": callback,
        "registered_identity_step": registered,
        "verification_result": {
            "verified_at": iso(session.verified_at),
            "note": session.verification_note,
            "failed_attempts": session.failed_attempts,
            "max_attempts": session.max_attempts,
        },
        "expires_at": iso(session.expires_at),
        "created_at": iso(session.created_at),
        "updated_at": iso(session.updated_at),
        "events": [serialize_event(e) for e in session.events],
        "report_id": _report_id(db, session.id),
        "limitations": VERIFICATION_LIMITATIONS,
        "note": "Media findings, identity status and request indicators are separate sections and are never merged into one score.",
    }


def _validate_media_job(db: DBSession, owner_id: int, job_id: int | None, expected_type: str, label: str) -> AnalysisJob | None:
    if job_id is None:
        return None
    job = db.get(AnalysisJob, int(job_id))
    if job is None or job.owner_id != owner_id:
        raise VerificationError(f"Linked {label} job was not found", 404)
    if job.media_type != expected_type:
        raise VerificationError(f"Linked job is not an {expected_type} job", 422)
    if job.status != "COMPLETED":
        raise VerificationError(f"Linked {label} job must be COMPLETED before it can be used for verification", 422)
    return job


def create_session(
    db: DBSession,
    owner_id: int,
    *,
    claimed_identity: str,
    channel: str,
    request_text: str,
    verification_method: str,
    trusted_identity_id: int,
    audio_job_id: int | None = None,
    video_job_id: int | None = None,
    challenge_delivery: str = "MANUAL",
    ip: str | None = None,
    ua: str | None = None,
) -> tuple[VerificationSession, str | None, Any | None]:
    claimed_identity = claimed_identity.strip()
    channel = channel.strip().upper()
    verification_method = verification_method.strip().upper()
    if not claimed_identity or len(claimed_identity) > 160:
        raise VerificationError("claimed_identity is required and must be at most 160 characters", 422)
    if channel not in CHANNELS:
        raise VerificationError(f"channel must be one of: {', '.join(CHANNELS)}", 422)
    if verification_method not in METHODS:
        raise VerificationError(f"verification_method must be one of: {', '.join(METHODS)}", 422)
    if len(request_text or "") > 5000:
        raise VerificationError("request_text is too long (maximum 5000 characters)", 422)

    identity = db.get(TrustedIdentity, int(trusted_identity_id))
    if identity is None or identity.owner_id != owner_id:
        raise VerificationError("trusted_identity_id was not found", 404)
    expected_kind = "REGISTERED_IDENTITY" if verification_method == "REGISTERED_IDENTITY" else "TRUSTED_CONTACT"
    if identity.kind != expected_kind or not identity.is_active:
        raise VerificationError(
            f"{verification_method} requires an active {expected_kind} trusted identity", 422
        )
    audio_job = _validate_media_job(db, owner_id, audio_job_id, "AUDIO", "audio")
    video_job = _validate_media_job(db, owner_id, video_job_id, "VIDEO", "video")

    assessment = assess_request(request_text)
    audio_finding = _media_finding(db, audio_job.id if audio_job else None, "AUDIO", owner_id)
    video_finding = _media_finding(db, video_job.id if video_job else None, "VIDEO", owner_id)
    actions = recommended_actions(
        assessment["indicators"],
        request_text,
        "PENDING",
        audio_finding["classification"],
        video_finding["classification"],
    )

    delivery_mode = (challenge_delivery or "MANUAL").strip().upper()
    if delivery_mode not in ("MANUAL", "EMAIL"):
        raise VerificationError("challenge_delivery must be MANUAL or EMAIL", 422)
    if delivery_mode == "EMAIL" and verification_method != "CHALLENGE_RESPONSE":
        raise VerificationError("Email challenge delivery requires the CHALLENGE_RESPONSE method", 422)
    if delivery_mode == "EMAIL" and "@" not in (identity.identifier or ""):
        raise VerificationError(
            "The trusted contact has no email address. Register a trusted contact with an email address, or use manual delivery.",
            422,
        )

    session = VerificationSession(
        owner_id=owner_id,
        claimed_identity=claimed_identity,
        channel=channel,
        request_text=request_text or "",
        verification_method=verification_method,
        trusted_identity_id=identity.id,
        status="PENDING",
        audio_job_id=audio_job.id if audio_job else None,
        video_job_id=video_job.id if video_job else None,
        request_indicators=assessment["indicators"],
        indicator_details=assessment["details"],
        recommended_action=actions,
        expires_at=in_seconds(600 if verification_method == "CHALLENGE_RESPONSE" else 1800),
        failed_attempts=0,
        max_attempts=5,
        challenge_delivery=delivery_mode if verification_method == "CHALLENGE_RESPONSE" else None,
        challenge_delivery_status="NOT_DELIVERED" if verification_method == "CHALLENGE_RESPONSE" else None,
    )
    db.add(session)
    db.flush()

    _event(db, session, "SESSION_CREATED", f"Verification session opened with method {verification_method}.", owner_id, outcome="PENDING", ip=ip)
    manual_code: str | None = None
    delivery_result: Any | None = None
    if verification_method == "CHALLENGE_RESPONSE":
        manual_code = _issue_challenge(session)
        _event(
            db,
            session,
            "CHALLENGE_ISSUED",
            "One-time challenge issued. The value is stored only as a salted hash.",
            owner_id,
            outcome="PENDING",
            ip=ip,
        )
    elif verification_method == "TRUSTED_CALLBACK":
        session.callback_reference = new_callback_reference()
        _event(
            db,
            session,
            "CALLBACK_REFERENCE_ISSUED",
            "Callback reference issued. The recipient must call the previously registered number independently.",
            owner_id,
            outcome="PENDING",
            ip=ip,
        )
    else:
        _event(
            db,
            session,
            "REGISTERED_IDENTITY_CHECK_REQUESTED",
            "Recipient must confirm the request through the registered account using the enrollment code.",
            owner_id,
            outcome="PENDING",
            ip=ip,
        )

    report = Report(
        owner_id=owner_id,
        kind="VERIFICATION",
        title=f"Communication verification - {claimed_identity}",
        verification_session_id=session.id,
        content={},
    )
    db.add(report)
    write_audit(
        db,
        "verification.session_created",
        "verification_session",
        session.session_id,
        owner_id,
        {
            "method": verification_method,
            "channel": channel,
            "indicators": assessment["indicators"],
            "audio_job_id": audio_job.job_id if audio_job else None,
            "video_job_id": video_job.job_id if video_job else None,
        },
        ip,
        ua,
    )
    db.commit()
    db.refresh(session)

    if verification_method == "CHALLENGE_RESPONSE" and delivery_mode == "EMAIL":
        try:
            delivery_result = deliver_challenge(db, session, owner_id, ip, ua)
        except VerificationError:
            # The session stays PENDING with delivery_status FAILED/NOT_DELIVERED.
            delivery_result = None
        manual_code = None  # the operator must never see an emailed challenge value

    return session, manual_code, delivery_result


def expire_if_needed(db: DBSession, session: VerificationSession, ip: str | None = None) -> bool:
    if session.status != "PENDING" or session.expires_at is None:
        return False
    expires = session.expires_at
    now = utcnow()
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=now.tzinfo)
    if now < expires:
        return False
    session.status = "EXPIRED"
    session.verification_note = "Verification window expired before confirmation."
    session.challenge_code = None
    session.challenge_hash = None
    session.challenge_salt = None
    _event(db, session, "SESSION_EXPIRED", "Verification session expired before a confirmation was received.", session.owner_id, outcome="EXPIRED", ip=ip)
    write_audit(
        db,
        "verification.session_expired",
        "verification_session",
        session.session_id,
        session.owner_id,
        {"method": session.verification_method},
        ip,
        None,
    )
    db.commit()
    db.refresh(session)
    return True


def _require_pending(session: VerificationSession) -> None:
    if session.status != "PENDING":
        raise VerificationError(f"Verification session is already {session.status}", 409)


def _record_failed_attempt(db: DBSession, session: VerificationSession, event_type: str, message: str, actor_id: int, ip: str | None, note: str) -> None:
    session.failed_attempts = int(session.failed_attempts or 0) + 1
    remaining = max(0, int(session.max_attempts or 5) - session.failed_attempts)
    if remaining <= 0:
        session.status = "FAILED"
        session.verification_note = note
        session.challenge_code = None
        session.challenge_hash = None
        session.challenge_salt = None
        _event(db, session, "VERIFICATION_FAILED", f"{message} Maximum attempts reached.", actor_id, outcome="FAILED", ip=ip)
        write_audit(db, "verification.failed", "verification_session", session.session_id, actor_id, {"method": session.verification_method, "reason": "max_attempts"}, ip, None)
    else:
        _event(db, session, event_type, f"{message} Attempts remaining: {remaining}.", actor_id, outcome="REJECTED", ip=ip)
        write_audit(db, "verification.attempt_failed", "verification_session", session.session_id, actor_id, {"method": session.verification_method, "remaining": remaining}, ip, None)
    db.commit()


def _verify_success(db: DBSession, session: VerificationSession, actor_id: int, note: str, event_type: str, detail: str, ip: str | None = None) -> None:
    session.status = "VERIFIED"
    session.verified_at = utcnow()
    session.verification_note = note
    session.challenge_code = None
    session.challenge_hash = None
    session.challenge_salt = None
    session.failed_attempts = 0
    _event(db, session, event_type, detail, actor_id, outcome="VERIFIED", ip=ip)
    write_audit(db, "verification.verified", "verification_session", session.session_id, actor_id, {"method": session.verification_method}, ip, None)
    db.commit()
    db.refresh(session)


def confirm_challenge(db: DBSession, session: VerificationSession, code: str, actor_id: int, ip: str | None = None) -> VerificationSession:
    if session.verification_method != "CHALLENGE_RESPONSE":
        raise VerificationError("This session does not use challenge-response", 409)
    if expire_if_needed(db, session, ip):
        raise VerificationError("Verification session has expired", 409)
    _require_pending(session)
    submitted = (code or "").strip().upper()
    if not submitted:
        raise VerificationError("Challenge code is required", 422)
    expected_hash = session.challenge_hash
    candidate_hash = hash_one_time_code(submitted, session.challenge_salt) if session.challenge_salt else None
    if expected_hash and candidate_hash and hmac.compare_digest(candidate_hash, expected_hash):
        _verify_success(
            db,
            session,
            actor_id,
            "One-time challenge was returned through the channel indicated by the recipient.",
            "VERIFICATION_CONFIRMED",
            "Challenge code matched. Identity is VERIFIED for this session based on the recipient's independent channel check.",
            ip,
        )
        return session
    _record_failed_attempt(db, session, "CHALLENGE_FAILED", "Incorrect challenge code.", actor_id, ip, "Challenge attempts exhausted.")
    raise VerificationError("Challenge code is incorrect", 400)


def confirm_callback(db: DBSession, session: VerificationSession, reference: str, outcome: str, attested: bool, actor_id: int, ip: str | None = None) -> VerificationSession:
    if session.verification_method != "TRUSTED_CALLBACK":
        raise VerificationError("This session does not use trusted callback", 409)
    if expire_if_needed(db, session, ip):
        raise VerificationError("Verification session has expired", 409)
    _require_pending(session)
    outcome = (outcome or "").strip().lower()
    if outcome not in CALLBACK_OUTCOMES:
        raise VerificationError(f"outcome must be one of: {', '.join(CALLBACK_OUTCOMES)}", 422)
    if attested is not True:
        raise VerificationError("You must attest that you called the previously registered number", 422)
    submitted = (reference or "").strip().upper()
    if not session.callback_reference or not submitted or not hmac.compare_digest(submitted, session.callback_reference.upper()):
        _record_failed_attempt(db, session, "CALLBACK_REFERENCE_MISMATCH", "Callback reference did not match.", actor_id, ip, "Callback reference attempts exhausted.")
        raise VerificationError("Callback reference is incorrect", 400)
    if outcome == "confirmed":
        _verify_success(
            db,
            session,
            actor_id,
            "Recipient attested that the person reached on the previously registered number confirmed the request and the callback reference.",
            "CALLBACK_CONFIRMED",
            "Callback confirmed using the previously registered number. Based on recipient attestation, identity is VERIFIED for this session.",
            ip,
        )
    else:
        session.status = "FAILED"
        session.verification_note = f"Trusted callback did not confirm identity (outcome: {outcome})."
        session.challenge_code = None
        _event(db, session, "CALLBACK_FAILED", f"Callback outcome was '{outcome}'. Identity is not verified.", actor_id, outcome="FAILED", ip=ip)
        write_audit(db, "verification.failed", "verification_session", session.session_id, actor_id, {"method": "TRUSTED_CALLBACK", "reason": outcome}, ip, None)
        db.commit()
    return session


def confirm_registered_identity(db: DBSession, session: VerificationSession, enrollment_code: str, actor_id: int, ip: str | None = None) -> VerificationSession:
    if session.verification_method != "REGISTERED_IDENTITY":
        raise VerificationError("This session does not use registered identity", 409)
    if expire_if_needed(db, session, ip):
        raise VerificationError("Verification session has expired", 409)
    _require_pending(session)
    identity = session.trusted_identity
    code = (enrollment_code or "").strip()
    if not code:
        raise VerificationError("Enrollment code is required", 422)
    if identity is None or identity.kind != "REGISTERED_IDENTITY" or not identity.enrollment_hash or not identity.enrollment_salt:
        raise VerificationError("The linked registered identity is unavailable", 409)
    if verify_one_time_code(code, identity.enrollment_salt, identity.enrollment_hash):
        _verify_success(
            db,
            session,
            actor_id,
            f"Enrollment code for registered identity '{identity.label}' matched the stored secret.",
            "REGISTERED_IDENTITY_CONFIRMED",
            "Registered identity enrollment code matched. Identity is VERIFIED for this session through the pre-registered identity.",
            ip,
        )
        return session
    _record_failed_attempt(db, session, "REGISTERED_IDENTITY_FAILED", "Incorrect enrollment code.", actor_id, ip, "Enrollment code attempts exhausted.")
    raise VerificationError("Enrollment code is incorrect", 400)

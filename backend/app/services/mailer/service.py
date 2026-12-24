"""Email delivery service: retries, delivery records and safe status reporting."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.security import mask_email
from app.models.entities import EmailDelivery
from app.services.mailer.base import (
    STATUS_FAILED,
    DeliveryResult,
    EmailMessage,
)
from app.services.mailer.providers import build_provider, sleep_before_retry

logger = logging.getLogger("app.email")

# Purpose labels stored with every delivery attempt.
PURPOSE_VERIFICATION = "EMAIL_VERIFICATION"
PURPOSE_PASSWORD_RESET = "PASSWORD_RESET"
PURPOSE_VERIFICATION_REMINDER = "EMAIL_VERIFICATION_REMINDER"
PURPOSE_CHALLENGE = "COMMUNICATION_CHALLENGE"
PURPOSE_SECURITY_NOTICE = "SECURITY_NOTICE"


def _record(
    db: DBSession,
    *,
    user_id: int | None,
    purpose: str,
    recipient: str,
    result: DeliveryResult,
) -> EmailDelivery:
    entry = EmailDelivery(
        user_id=user_id,
        purpose=purpose,
        recipient_masked=mask_email(recipient),
        provider=result.provider,
        status=result.status,
        provider_message_id=result.provider_message_id,
        error_code=result.error_code,
        attempts=result.attempts,
    )
    db.add(entry)
    db.flush()
    return entry


def deliver(
    db: DBSession,
    message: EmailMessage,
    *,
    purpose: str,
    user_id: int | None = None,
    max_attempts: int | None = None,
) -> DeliveryResult:
    """Send one message and record the outcome.

    Retries only on transient provider failures. The caller owns the
    transaction. Tokens are never logged and never stored here.
    """
    provider = build_provider()
    attempts_allowed = max(1, int(max_attempts or settings.EMAIL_MAX_ATTEMPTS))
    result = DeliveryResult(delivered=False, provider=provider.name, status=STATUS_FAILED, error_code="not_attempted")
    for attempt in range(1, attempts_allowed + 1):
        result = provider.send(message)  # type: ignore[attr-defined]
        result.attempts = attempt
        if result.delivered or not result.transient:
            break
        if attempt < attempts_allowed:
            sleep_before_retry(attempt)

    if result.delivered:
        logger.info("Email delivered by %s (purpose=%s)", result.provider, purpose)
    elif result.status == STATUS_FAILED:
        logger.warning(
            "Email delivery failed by %s after %s attempt(s) (purpose=%s, code=%s)",
            result.provider,
            result.attempts,
            purpose,
            result.error_code,
        )
    _record(db, user_id=user_id, purpose=purpose, recipient=message.to, result=result)
    return result


def provider_status() -> dict:
    provider = build_provider()
    configured = bool(provider.configured())  # type: ignore[attr-defined]
    return {
        "provider": provider.name,
        "configured": configured,
        "sender": mask_email(settings.EMAIL_FROM) if settings.EMAIL_FROM else None,
        "produces_real_delivery": provider.name == "resend" and configured,
    }

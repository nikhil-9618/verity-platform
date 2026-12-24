"""Transactional email package."""
from app.services.mailer.base import (
    STATUS_FAILED,
    STATUS_NOT_DELIVERED,
    STATUS_SENT,
    STATUS_SKIPPED,
    DeliveryResult,
    EmailMessage,
)
from app.services.mailer.service import (
    PURPOSE_CHALLENGE,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_SECURITY_NOTICE,
    PURPOSE_VERIFICATION,
    PURPOSE_VERIFICATION_REMINDER,
    deliver,
    provider_status,
)
from app.services.mailer.templates import (
    challenge_email,
    password_reset_email,
    verification_email,
)

__all__ = [
    "DeliveryResult",
    "EmailMessage",
    "STATUS_SENT",
    "STATUS_FAILED",
    "STATUS_NOT_DELIVERED",
    "STATUS_SKIPPED",
    "PURPOSE_VERIFICATION",
    "PURPOSE_VERIFICATION_REMINDER",
    "PURPOSE_PASSWORD_RESET",
    "PURPOSE_CHALLENGE",
    "PURPOSE_SECURITY_NOTICE",
    "deliver",
    "provider_status",
    "verification_email",
    "password_reset_email",
    "challenge_email",
]

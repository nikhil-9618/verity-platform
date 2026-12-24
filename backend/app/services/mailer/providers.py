"""Email provider adapters.

Only adapters that really deliver return STATUS_SENT. The development adapter
records NOT_DELIVERED so a local run can never be mistaken for real delivery.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.core.config import settings
from app.services.mailer.base import (
    STATUS_FAILED,
    STATUS_NOT_DELIVERED,
    STATUS_SENT,
    STATUS_SKIPPED,
    DeliveryResult,
    EmailMessage,
)

logger = logging.getLogger("app.email")


class DisabledProvider:
    name = "disabled"

    def configured(self) -> bool:
        return True

    def send(self, message: EmailMessage) -> DeliveryResult:
        logger.info("Email provider is disabled; message was not sent (subject=%s)", message.subject)
        return DeliveryResult(
            delivered=False,
            provider=self.name,
            status=STATUS_SKIPPED,
            error_code="provider_disabled",
            attempts=0,
        )


class DevelopmentProvider:
    """Local adapter. It never contacts a network and never claims delivery."""

    name = "development"

    def configured(self) -> bool:
        return True

    def send(self, message: EmailMessage) -> DeliveryResult:
        logger.info(
            "Development email adapter: no email was sent. Set EMAIL_PROVIDER=resend to deliver real mail. subject=%s",
            message.subject,
        )
        return DeliveryResult(
            delivered=False,
            provider=self.name,
            status=STATUS_NOT_DELIVERED,
            error_code="development_adapter",
            attempts=1,
        )


class SmtpProvider:  # pragma: no cover - reserved adapter, not enabled yet
    """Placeholder for a future SMTP adapter. Must be implemented before use."""

    name = "smtp"

    def configured(self) -> bool:
        return False

    def send(self, message: EmailMessage) -> DeliveryResult:
        return DeliveryResult(
            delivered=False,
            provider=self.name,
            status=STATUS_FAILED,
            error_code="smtp_not_implemented",
        )


class ResendProvider:
    name = "resend"

    def __init__(self) -> None:
        self.api_key = settings.RESEND_API_KEY
        self.sender = settings.EMAIL_FROM
        self.from_name = settings.EMAIL_FROM_NAME

    def configured(self) -> bool:
        return bool(self.api_key and self.sender)

    def _from_header(self) -> str:
        if self.from_name:
            return f"{self.from_name} <{self.sender}>"
        return self.sender

    def send(self, message: EmailMessage) -> DeliveryResult:
        if not self.configured():
            return DeliveryResult(
                delivered=False,
                provider=self.name,
                status=STATUS_FAILED,
                error_code="provider_not_configured",
                attempts=0,
            )
        payload = {
            "from": self._from_header(),
            "to": [message.to],
            "subject": message.subject,
            "html": message.html,
            "text": message.text,
        }
        try:
            response = httpx.post(
                settings.RESEND_API_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=settings.EMAIL_TIMEOUT_SECONDS,
            )
        except httpx.HTTPError as exc:
            logger.warning("Resend request failed: %s", exc.__class__.__name__)
            return DeliveryResult(
                delivered=False,
                provider=self.name,
                status=STATUS_FAILED,
                error_code="network_error",
                attempts=1,
                transient=True,
            )

        if response.status_code in (200, 201, 202):
            message_id = None
            try:
                message_id = (response.json() or {}).get("id")
            except ValueError:
                message_id = None
            if not message_id and response.status_code not in (200, 201, 202):
                return DeliveryResult(
                    delivered=False,
                    provider=self.name,
                    status=STATUS_FAILED,
                    error_code="unexpected_response",
                    attempts=1,
                )
            return DeliveryResult(
                delivered=True,
                provider=self.name,
                status=STATUS_SENT,
                provider_message_id=str(message_id)[:128] if message_id else None,
                attempts=1,
            )

        transient = response.status_code == 429 or response.status_code >= 500
        error_code = f"http_{response.status_code}"
        logger.warning("Resend rejected the message with status %s", response.status_code)
        return DeliveryResult(
            delivered=False,
            provider=self.name,
            status=STATUS_FAILED,
            error_code=error_code,
            attempts=1,
            transient=transient,
        )


def build_provider() -> object:
    provider = settings.EMAIL_PROVIDER
    if provider == "resend":
        return ResendProvider()
    if provider == "smtp":
        return SmtpProvider()
    if provider == "disabled":
        return DisabledProvider()
    return DevelopmentProvider()


def retry_delay(attempt: int) -> float:
    """Bounded exponential backoff. attempt starts at 1."""
    base = max(0.0, settings.EMAIL_RETRY_BACKOFF_SECONDS)
    return min(base * (2 ** max(0, attempt - 1)), 8.0)


def sleep_before_retry(attempt: int) -> None:
    delay = retry_delay(attempt)
    if delay:
        time.sleep(delay)

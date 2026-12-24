"""Provider-neutral types for transactional email."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

# Delivery status values stored in email_deliveries.status.
STATUS_SENT = "SENT"
STATUS_FAILED = "FAILED"
STATUS_NOT_DELIVERED = "NOT_DELIVERED"
STATUS_SKIPPED = "SKIPPED"


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    html: str
    text: str


@dataclass
class DeliveryResult:
    delivered: bool
    provider: str
    status: str
    provider_message_id: str | None = None
    error_code: str | None = None
    attempts: int = 0
    transient: bool = False
    detail: str = field(default="", repr=False)

    def public(self, recipient_masked: str) -> dict:
        """Safe payload for API responses. Never contains tokens or message bodies."""
        return {
            "status": self.status,
            "provider": self.provider,
            "delivered": self.delivered,
            "recipient_masked": recipient_masked,
            "attempts": self.attempts,
        }


@runtime_checkable
class EmailProvider(Protocol):
    name: str

    def configured(self) -> bool: ...

    def send(self, message: EmailMessage) -> DeliveryResult: ...

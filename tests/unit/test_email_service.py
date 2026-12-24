from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.services.mailer import EmailMessage, deliver, provider_status
from app.services.mailer.base import STATUS_FAILED, STATUS_NOT_DELIVERED, STATUS_SENT
from app.services.mailer.providers import DevelopmentProvider, ResendProvider
from app.database.session import SessionLocal
from app.models.entities import EmailDelivery

MESSAGE = EmailMessage(
    to="analyst@example.test",
    subject="Verify your email address",
    html="<p>Use the link</p>",
    text="Use the link",
)


def _records(purpose: str) -> list[EmailDelivery]:
    db = SessionLocal()
    try:
        return db.query(EmailDelivery).filter(EmailDelivery.purpose == purpose).order_by(EmailDelivery.id.desc()).all()
    finally:
        db.close()


def test_development_adapter_never_claims_delivery(caplog):
    provider = DevelopmentProvider()
    with caplog.at_level(logging.INFO, logger="app.email"):
        result = provider.send(MESSAGE)
    assert result.delivered is False
    assert result.status == STATUS_NOT_DELIVERED
    assert result.provider == "development"
    assert "no email was sent" in caplog.text.lower()


def test_resend_success_is_recorded_without_tokens(client, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_secret_key_value")
    monkeypatch.setattr(settings, "EMAIL_FROM", "security@example.test")

    def fake_post(url, json=None, headers=None, timeout=None):
        assert url == settings.RESEND_API_URL
        assert headers["Authorization"].startswith("Bearer re_")
        assert json["to"] == ["analyst@example.test"]
        return httpx.Response(200, json={"id": "msg_123"})

    monkeypatch.setattr(httpx, "post", fake_post)
    db = SessionLocal()
    try:
        result = deliver(db, MESSAGE, purpose="SECURITY_NOTICE")
        db.commit()
    finally:
        db.close()
    assert result.delivered is True
    assert result.status == STATUS_SENT
    assert result.provider_message_id == "msg_123"
    record = _records("SECURITY_NOTICE")[0]
    # Only a masked address is stored, never the message body or a token.
    assert record.recipient_masked == "a*****t@example.test"
    assert "Use the link" not in str(record.__dict__)


def test_resend_failure_retries_are_bounded(monkeypatch, caplog):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_secret_key_value")
    monkeypatch.setattr(settings, "EMAIL_FROM", "security@example.test")
    monkeypatch.setattr(settings, "EMAIL_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(settings, "EMAIL_RETRY_BACKOFF_SECONDS", 0)
    calls = {"n": 0}

    def failing_post(*_args, **_kwargs):
        calls["n"] += 1
        return httpx.Response(503, json={"message": "unavailable"})

    monkeypatch.setattr(httpx, "post", failing_post)
    db = SessionLocal()
    try:
        with caplog.at_level(logging.WARNING, logger="app.email"):
            result = deliver(db, MESSAGE, purpose="PASSWORD_RESET")
        db.commit()
    finally:
        db.close()
    assert calls["n"] == 3
    assert result.delivered is False
    assert result.status == STATUS_FAILED
    assert result.attempts == 3
    assert "re_secret_key_value" not in caplog.text
    assert "Use the link" not in caplog.text


def test_unconfigured_resend_fails_without_attempting(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    monkeypatch.setattr(settings, "EMAIL_FROM", "")

    def explode(*_args, **_kwargs):  # pragma: no cover - must not be called
        raise AssertionError("no request may be sent when the provider is not configured")

    monkeypatch.setattr(httpx, "post", explode)
    db = SessionLocal()
    try:
        result = deliver(db, MESSAGE, purpose="EMAIL_VERIFICATION")
        db.commit()
    finally:
        db.close()
    assert result.delivered is False
    assert result.error_code == "provider_not_configured"
    status = provider_status()
    assert status["provider"] == "resend"
    assert status["configured"] is False
    assert status["produces_real_delivery"] is False


def test_resend_provider_requires_key_and_sender(monkeypatch):
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    monkeypatch.setattr(settings, "EMAIL_FROM", "")
    assert ResendProvider().configured() is False
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_key")
    assert ResendProvider().configured() is False
    monkeypatch.setattr(settings, "EMAIL_FROM", "security@example.test")
    assert ResendProvider().configured() is True

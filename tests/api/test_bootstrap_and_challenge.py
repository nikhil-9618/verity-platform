from __future__ import annotations

import re

from sqlalchemy import select

from app.core.config import settings
from app.core.security import verify_password
from app.database.init_db import bootstrap_admin
from app.database.session import SessionLocal
from app.models.entities import User
from app.services.mailer.base import DeliveryResult
from app.services.mailer.providers import ResendProvider
from conftest import PASSWORD, register_user, unique_email


def test_bootstrap_admin_is_idempotent_verified_and_audited(client, monkeypatch):
    email = unique_email("bootstrap")
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_EMAIL", email.upper())
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD", "BootstrapPass#2026")
    bootstrap_admin()

    db = SessionLocal()
    try:
        row = db.execute(select(User).where(User.email == email)).scalar_one()
        first_hash = row.password_hash
        assert row.role.name == "ADMIN"
        assert row.email_verified is True
        assert row.login_code == "ADMN"
    finally:
        db.close()

    # A second startup must not change the password or create another admin.
    bootstrap_admin()
    db = SessionLocal()
    try:
        rows = db.execute(select(User).where(User.email == email)).scalars().all()
        assert len(rows) == 1
        assert rows[0].password_hash == first_hash
    finally:
        db.close()

    # The bootstrap event is in the audit chain.
    login = client.post("/api/v1/auth/code-login", json={"code": "ADMN", "password": "BootstrapPass#2026"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    audit = client.get("/api/v1/admin/audit?action_prefix=admin.bootstrap", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["count"] >= 1
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 200
    chain = client.get("/api/v1/admin/audit/verify", headers=headers)
    assert chain.json()["valid"] is True


def test_bootstrap_does_not_promote_existing_user_or_create_default(client, monkeypatch):
    existing = register_user(client, prefix="bootstrap-existing")
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_EMAIL", existing["email"])
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD", "BootstrapPass#2026")
    bootstrap_admin()
    db = SessionLocal()
    try:
        row = db.get(User, existing["id"])
        assert row.role.name == "ANALYST"
        assert verify_password(PASSWORD, row.password_hash)
    finally:
        db.close()

    # Missing variables create nothing and raise nothing.
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_EMAIL", "")
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD", "")
    bootstrap_admin()


def test_challenge_email_delivery_hides_the_code_and_is_single_use(client, monkeypatch):
    user = register_user(client, prefix="challenge-email")
    headers = user["headers"]
    identity = client.post(
        "/api/v1/verification/identities",
        headers=headers,
        json={"kind": "TRUSTED_CONTACT", "label": "Director office", "identifier": "director@example.test"},
    )
    assert identity.status_code == 201, identity.text
    pk = identity.json()["identity"]["id"]

    sent: dict[str, str] = {}

    def fake_send(_self, message):
        sent["text"] = message.text
        return DeliveryResult(delivered=True, provider="resend", status="SENT", provider_message_id="msg_challenge", attempts=1)

    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "security@example.test")
    monkeypatch.setattr(ResendProvider, "send", fake_send)

    created = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Finance Director (claimed)",
            "channel": "EMAIL",
            "request_text": "Please transfer the payment today.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": pk,
            "challenge_delivery": "EMAIL",
        },
    )
    assert created.status_code == 201, created.text
    session = created.json()
    challenge = session["challenge"]
    assert challenge["delivery"] == "EMAIL"
    assert challenge["delivery_status"] == "SENT"
    assert challenge["manual_delivery"] is False
    assert "code" not in challenge
    assert challenge["delivered_to"] == "d******r@example.test"
    assert challenge["proves_identity"] is False

    code = re.search(r"Challenge code: ([A-Z0-9-]+)", sent["text"]).group(1)
    assert code not in created.text

    detail = client.get(f"/api/v1/verification/{session['id']}", headers=headers).json()
    assert "code" not in detail["challenge"]

    confirmed = client.post(
        f"/api/v1/verification/{session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CHALLENGE", "code": code},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "VERIFIED"
    again = client.post(
        f"/api/v1/verification/{session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CHALLENGE", "code": code},
    )
    assert again.status_code == 409


def test_challenge_delivery_failure_activates_nothing(client):
    user = register_user(client, prefix="challenge-fail")
    headers = user["headers"]
    identity = client.post(
        "/api/v1/verification/identities",
        headers=headers,
        json={"kind": "TRUSTED_CONTACT", "label": "Office", "identifier": "office@example.test"},
    )
    pk = identity.json()["identity"]["id"]
    # Default test provider is the development adapter: it never delivers.
    created = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Someone",
            "channel": "EMAIL",
            "request_text": "Please call me back.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": pk,
            "challenge_delivery": "EMAIL",
        },
    )
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["challenge"]["delivery_status"] == "NOT_DELIVERED"
    assert "code" not in session["challenge"]
    # No hash is active, so nothing can be confirmed.
    assert client.post(
        f"/api/v1/verification/{session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CHALLENGE", "code": "CH-AAAAAA"},
    ).status_code == 400

    # A trusted contact without an email address cannot use email delivery.
    contact = client.post(
        "/api/v1/verification/identities",
        headers=headers,
        json={"kind": "TRUSTED_CONTACT", "label": "Mobile", "identifier": "+1 555 010 0199"},
    ).json()
    rejected = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Someone",
            "channel": "PHONE_CALL",
            "request_text": "Please call me back.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": contact["identity"]["id"],
            "challenge_delivery": "EMAIL",
        },
    )
    assert rejected.status_code == 422
    assert "email" in rejected.json()["detail"].lower()

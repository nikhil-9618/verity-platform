from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select, update

from app.core.config import settings
from app.core.security import create_access_token, verify_password
from app.core.timeutil import utcnow
from app.database.init_db import bootstrap_admin
from app.database.session import SessionLocal
from app.models.entities import OneTimeToken, User
from app.services.account_tokens import PURPOSE_RESET, PURPOSE_VERIFICATION, issue_token
from app.services.mailer.base import DeliveryResult
from app.services.mailer.providers import ResendProvider
from conftest import PASSWORD, register_user, unique_email

NEW_PASSWORD = "NewPassword#2027"


def _latest_token(user_id: int, purpose: str) -> OneTimeToken:
    db = SessionLocal()
    try:
        row = (
            db.execute(
                select(OneTimeToken)
                .where(OneTimeToken.user_id == user_id, OneTimeToken.purpose == purpose)
                .order_by(OneTimeToken.id.desc())
            )
            .scalars()
            .first()
        )
        assert row is not None
        return row
    finally:
        db.close()


def _expire_latest_token(user_id: int, purpose: str) -> None:
    db = SessionLocal()
    try:
        row = (
            db.execute(
                select(OneTimeToken)
                .where(OneTimeToken.user_id == user_id, OneTimeToken.purpose == purpose)
                .order_by(OneTimeToken.id.desc())
            )
            .scalars()
            .first()
        )
        assert row is not None
        db.execute(
            update(OneTimeToken)
            .where(OneTimeToken.id == row.id)
            .values(expires_at=utcnow() - timedelta(minutes=1))
        )
        db.commit()
    finally:
        db.close()


def test_verification_token_is_single_use_expiring_and_resendable(client):
    email = unique_email("verify")
    created = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Verify Me"})
    assert created.status_code == 201, created.text
    user_id = created.json()["user"]["id"]
    assert created.json()["email_verified"] is False
    # Only a hash is stored, never the raw token.
    row = _latest_token(user_id, PURPOSE_VERIFICATION)
    assert len(row.token_hash) == 64
    assert row.used_at is None

    # Reuse after success is rejected.
    from conftest import issue_verification_token

    raw = issue_verification_token(user_id)
    ok = client.post("/api/v1/auth/verify-email", json={"token": raw})
    assert ok.status_code == 200, ok.text
    assert ok.json()["email_verified"] is True
    reused = client.post("/api/v1/auth/verify-email", json={"token": raw})
    assert reused.status_code == 400
    assert "already used" in reused.json()["detail"].lower()

    # Expired tokens are rejected.
    other_email = unique_email("expired")
    other = client.post("/api/v1/auth/register", json={"email": other_email, "password": PASSWORD, "full_name": "Expired"})
    other_id = other.json()["user"]["id"]
    expired_raw = issue_verification_token(other_id)
    _expire_latest_token(other_id, PURPOSE_VERIFICATION)
    expired = client.post("/api/v1/auth/verify-email", json={"token": expired_raw})
    assert expired.status_code == 400
    assert "expired" in expired.json()["detail"].lower()
    # The expired account stays unverified and cannot sign in.
    blocked = client.post("/api/v1/auth/login", json={"email": other_email, "password": PASSWORD})
    assert blocked.status_code == 403

    # Resend issues a new token, replaces the old unused one, and stays generic.
    before = _latest_token(other_id, PURPOSE_VERIFICATION).id
    resend = client.post("/api/v1/auth/resend-verification", json={"email": other_email})
    assert resend.status_code == 202
    assert "if an unverified account" in resend.json()["message"].lower()
    assert _latest_token(other_id, PURPOSE_VERIFICATION).id != before

    # Unknown addresses get the same answer: no account enumeration.
    unknown = client.post("/api/v1/auth/resend-verification", json={"email": unique_email("nobody")})
    assert unknown.status_code == 202
    assert unknown.json()["message"] == resend.json()["message"]


def test_unverified_account_is_blocked_by_the_api_even_with_a_valid_token(client):
    email = unique_email("blocked")
    created = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Blocked"})
    assert created.status_code == 201
    user_id = created.json()["user"]["id"]

    db = SessionLocal()
    try:
        role = db.get(User, user_id).role.name
    finally:
        db.close()
    token, _expires = create_access_token(user_id, role, 1)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/analysis/summary", headers=headers).status_code == 403
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 403
    assert client.post("/api/v1/verification/identities", headers=headers, json={"kind": "TRUSTED_CONTACT", "label": "Office", "identifier": "office@example.test"}).status_code == 403


def test_provider_failure_keeps_a_recoverable_pending_account(client, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "")
    monkeypatch.setattr(settings, "EMAIL_FROM", "security@example.test")
    email = unique_email("providerfail")
    created = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Provider Fail"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["verification_required"] is True
    assert body["email_delivery"]["delivered"] is False
    assert body["email_delivery"]["status"] == "FAILED"
    assert "could not be delivered" in body["message"].lower()
    assert "access_token" not in body

    # The account is recoverable: a later resend (with a working provider) delivers.
    delivered: list[str] = []

    def fake_send(_self, message):
        delivered.append(message.to)
        return DeliveryResult(delivered=True, provider="resend", status="SENT", provider_message_id="msg_ok", attempts=1)

    monkeypatch.setattr(ResendProvider, "send", fake_send)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key")
    resend = client.post("/api/v1/auth/resend-verification", json={"email": email})
    assert resend.status_code == 202
    assert delivered == [email]
    # The pending account is still unverified, never silently activated.
    from conftest import verify_registered_email

    verify_registered_email(client, body["user"]["id"])
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_password_reset_is_generic_single_use_and_revokes_sessions(client):
    user = register_user(client, prefix="reset")
    # Unknown address: same status and body as a real account.
    real = client.post("/api/v1/auth/forgot-password", json={"email": user["email"]})
    assert real.status_code == 202
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": unique_email("ghost")})
    assert unknown.status_code == 202
    assert real.json() == unknown.json()

    db = SessionLocal()
    try:
        row = db.get(User, user["id"])
        raw = issue_token(db, row, PURPOSE_RESET)
        db.commit()
    finally:
        db.close()

    weak = client.post("/api/v1/auth/reset-password", json={"token": raw, "new_password": "short"})
    assert weak.status_code == 422

    reset = client.post("/api/v1/auth/reset-password", json={"token": raw, "new_password": NEW_PASSWORD})
    assert reset.status_code == 200, reset.text
    # Reuse fails.
    assert client.post("/api/v1/auth/reset-password", json={"token": raw, "new_password": NEW_PASSWORD}).status_code == 400

    # Existing access token and refresh token are invalid after the reset.
    assert client.get("/api/v1/auth/me", headers=user["headers"]).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": PASSWORD}).status_code == 401
    relogin = client.post("/api/v1/auth/login", json={"email": user["email"], "password": NEW_PASSWORD})
    assert relogin.status_code == 200
    assert relogin.json()["user"]["email_verified"] is True

    db = SessionLocal()
    try:
        stored = db.get(User, user["id"]).password_hash
    finally:
        db.close()
    assert stored.startswith("$argon2id$")
    assert verify_password(NEW_PASSWORD, stored)


def test_expired_reset_token_is_rejected(client):
    user = register_user(client, prefix="reset-expired")
    db = SessionLocal()
    try:
        row = db.get(User, user["id"])
        raw = issue_token(db, row, PURPOSE_RESET)
        db.commit()
    finally:
        db.close()
    _expire_latest_token(user["id"], PURPOSE_RESET)
    response = client.post("/api/v1/auth/reset-password", json={"token": raw, "new_password": NEW_PASSWORD})
    assert response.status_code == 400
    assert "invalid or has expired" in response.json()["detail"].lower()
    # The old password still works: an expired link changes nothing.
    assert client.post("/api/v1/auth/login", json={"email": user["email"], "password": PASSWORD}).status_code == 200


def test_bootstrap_admin_is_idempotent_verified_and_audited(client, monkeypatch):
    email = unique_email("bootstrap")
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_EMAIL", email.upper())
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD", "BootstrapPass#2026")
    bootstrap_admin()

    db = SessionLocal()
    try:
        row = db.execute(select(User).where(User.email == email)).scalar_one()
        first_hash = row.password_hash
        admin_id = row.id
        assert row.role.name == "ADMIN"
        assert row.email_verified is True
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
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "BootstrapPass#2026"})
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

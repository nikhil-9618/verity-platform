from __future__ import annotations

import json

from conftest import FIXTURE_VIDEO_MANIPULATED, register_user, submit_and_run, upload_file, FIXTURE_AUDIO


def _identity(client, headers, kind="TRUSTED_CONTACT", label="Finance Director office", identifier="+1 555 010 0199"):
    response = client.post(
        "/api/v1/verification/identities",
        headers=headers,
        json={"kind": kind, "label": label, "identifier": identifier},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _session(client, headers, identity_pk, method="CHALLENGE_RESPONSE", **extra):
    payload = {
        "claimed_identity": "Finance Director (claimed)",
        "channel": "VIDEO_CALL",
        "request_text": "This is urgent. Please transfer the payment today to the new bank details and keep this confidential.",
        "verification_method": method,
        "trusted_identity_id": identity_pk,
    }
    payload.update(extra)
    response = client.post("/api/v1/verification/sessions", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_challenge_response_workflow_and_failed_attempts(client):
    user = register_user(client, prefix="challenge")
    headers = user["headers"]
    identity = _identity(client, headers, kind="TRUSTED_CONTACT")
    assert identity["enrollment_code"] is None
    assert identity["identity"]["has_enrollment_secret"] is False
    pk = identity["identity"]["id"]

    session = _session(client, headers, pk, method="CHALLENGE_RESPONSE")
    assert session["status"] == "PENDING"
    assert session["identity_status"] == "PENDING"
    assert session["challenge"] is not None
    code = session["challenge"]["code"]
    assert code and len(code) >= 6
    assert session["media_findings"]["audio"]["classification"] == "NOT_AVAILABLE"
    assert session["media_findings"]["video"]["classification"] == "NOT_AVAILABLE"
    assert session["report_id"]

    indicators = set(session["request_indicators"])
    assert {"URGENT_PAYMENT", "UNUSUAL_REQUEST", "URGENCY_PRESSURE", "SECRECY_REQUEST", "NEW_PAYMENT_DETAILS"} <= indicators
    assert all(detail["rule_based"] for detail in session["indicator_details"])
    assert "DO_NOT_TRANSFER_FUNDS" in session["recommended_action"]
    assert "VERIFY_USING_TRUSTED_CHANNEL" in session["recommended_action"]
    assert "DO_NOT_ACT_ON_REQUEST_YET" in session["recommended_action"]
    assert "DO_NOT_TRANSFER_FUNDS" == session["recommended_action"][0]

    # Wrong challenge increments attempts and never verifies.
    wrong = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": "WRONG-CODE"})
    assert wrong.status_code == 400
    after_wrong = client.get(f"/api/v1/verification/{session['id']}", headers=headers).json()
    assert after_wrong["status"] == "PENDING"
    assert after_wrong["verification_result"]["failed_attempts"] == 1
    assert any(e["event_type"] == "CHALLENGE_FAILED" and e["outcome"] == "REJECTED" for e in after_wrong["events"])

    # Challenge-response sessions also expire; but the correct code verifies.
    confirmed = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": code.lower()})
    assert confirmed.status_code == 200, confirmed.text
    detail = confirmed.json()
    assert detail["status"] == "VERIFIED"
    assert detail["identity_status"] == "VERIFIED"
    assert detail["challenge"] is None
    assert detail["verification_result"]["verified_at"] is not None
    assert any(e["event_type"] == "VERIFICATION_CONFIRMED" and e["outcome"] == "VERIFIED" for e in detail["events"])
    assert "FOLLOW_ORGANIZATION_APPROVAL_PROCESS" in detail["recommended_action"]
    assert "DO_NOT_TRANSFER_FUNDS" not in detail["recommended_action"]
    # Rule indicators remain visible after verification; they are not erased by identity status.
    assert "URGENT_PAYMENT" in detail["request_indicators"]
    # Re-confirming a completed session is rejected.
    again = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": code})
    assert again.status_code == 409

    # The linked report shows identity VERIFIED but keeps indicators and disclaimer.
    report = client.get(f"/api/v1/reports/{session['report_id']}", headers=headers)
    assert report.status_code == 200
    snapshot = report.json()
    assert snapshot["kind"] == "VERIFICATION"
    assert snapshot["verification"]["status"] == "VERIFIED"
    assert snapshot["verification"]["identity_status"] == "VERIFIED"
    assert "URGENT_PAYMENT" in snapshot["verification"]["request_indicators"]
    assert snapshot["audio_findings"] is None and snapshot["video_findings"] is None
    assert snapshot["media_findings"] == {"audio": "NOT_AVAILABLE", "video": "NOT_AVAILABLE"}
    for forbidden in ("combined_score", "merged_score", "trust_score"):
        assert forbidden not in json.dumps(snapshot).lower()

    pdf = client.get(f"/api/v1/reports/{session['report_id']}/pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
    assert len(pdf.content) > 5000

    # Exhausting attempts locks the session as FAILED.
    session2 = _session(client, headers, pk, method="CHALLENGE_RESPONSE")
    wrong_code = "NOPE-" + (session2["challenge"]["code"][::-1])
    for _ in range(5):
        response = client.post(f"/api/v1/verification/{session2['id']}/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": wrong_code})
        assert response.status_code == 400
    locked = client.get(f"/api/v1/verification/{session2['id']}", headers=headers).json()
    assert locked["status"] == "FAILED"
    assert locked["challenge"] is None
    assert "DO_NOT_ACT_ON_REQUEST" in locked["recommended_action"]
    # Even the originally issued code cannot be used after lockout.
    late = client.post(f"/api/v1/verification/{session2['id']}/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": session2["challenge"]["code"]})
    assert late.status_code == 409


def test_registered_identity_and_callback_workflows(client):
    user = register_user(client, prefix="identity")
    headers = user["headers"]

    registered = _identity(client, headers, kind="REGISTERED_IDENTITY", label="Preview Finance Director", identifier="director@preview.example")
    enrollment_code = registered["enrollment_code"]
    assert enrollment_code and enrollment_code.startswith("ENR-")
    assert registered["identity"]["has_enrollment_secret"] is True
    reg_pk = registered["identity"]["id"]
    # The enrollment secret is never returned by list or session responses.
    listed = client.get("/api/v1/verification/identities", headers=headers)
    assert listed.status_code == 200
    assert enrollment_code not in listed.text

    session = _session(client, headers, reg_pk, method="REGISTERED_IDENTITY")
    assert session["registered_identity_step"] is not None
    assert session["challenge"] is None and session["callback"] is None
    wrong = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_REGISTERED_IDENTITY", "enrollment_code": "ENR-0000-0000-0000"})
    assert wrong.status_code == 400
    confirmed = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_REGISTERED_IDENTITY", "enrollment_code": enrollment_code})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "VERIFIED"

    # Method / identity kind mismatch is rejected.
    mismatch = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "CFO",
            "channel": "EMAIL",
            "request_text": "Please pay this invoice.",
            "verification_method": "REGISTERED_IDENTITY",
            "trusted_identity_id": _identity(client, headers, kind="TRUSTED_CONTACT", label="Office", identifier="+1 555 010 0101")["identity"]["id"],
        },
    )
    assert mismatch.status_code == 422

    contact = _identity(client, headers, kind="TRUSTED_CONTACT", label="CFO mobile", identifier="+1 555 010 0199")
    contact_pk = contact["identity"]["id"]

    # Trusted callback: attestation is required.
    callback_session = _session(client, headers, contact_pk, method="TRUSTED_CALLBACK")
    assert callback_session["callback"]["reference"]
    reference = callback_session["callback"]["reference"]
    assert callback_session["callback"]["registered_identifier_masked"] != "+1 555 010 0199"
    assert callback_session["callback"]["registered_identifier_masked"].startswith("+1")

    no_attest = client.post(
        f"/api/v1/verification/{callback_session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CALLBACK", "reference": reference, "outcome": "confirmed", "attested": False},
    )
    assert no_attest.status_code == 422

    bad_ref = client.post(
        f"/api/v1/verification/{callback_session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CALLBACK", "reference": "CB-WRONG", "outcome": "confirmed", "attested": True},
    )
    assert bad_ref.status_code == 400
    # Attestation is an explicit boolean from the client.
    confirmed_callback = client.post(
        f"/api/v1/verification/{callback_session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CALLBACK", "reference": reference, "outcome": "confirmed", "attested": True},
    )
    assert confirmed_callback.status_code == 200, confirmed_callback.text
    assert confirmed_callback.json()["status"] == "VERIFIED"

    # Mismatch outcome fails verification even with the right reference.
    failed_session = _session(client, headers, contact_pk, method="TRUSTED_CALLBACK")
    failed_ref = failed_session["callback"]["reference"]
    failed = client.post(
        f"/api/v1/verification/{failed_session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CALLBACK", "reference": failed_ref, "outcome": "identity_mismatch", "attested": True},
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "FAILED"
    assert "DO_NOT_ACT_ON_REQUEST" in failed.json()["recommended_action"]


def test_verification_links_media_without_merging_and_enforces_ownership(client):
    user = register_user(client, prefix="linked")
    other = register_user(client, prefix="linked-other")
    headers = user["headers"]

    _, video_job = submit_and_run(client, headers, "VIDEO", FIXTURE_VIDEO_MANIPULATED)
    assert video_job["video_result"]["classification"] == "SUSPICIOUS"
    video_pk = video_job["id"]

    # Unfinished jobs cannot be linked.
    media_audio = upload_file(client, headers, "AUDIO", FIXTURE_AUDIO)
    assert media_audio.status_code == 201
    queued_audio = client.post("/api/v1/audio/analyze", headers=headers, json={"media_id": media_audio.json()["id"]})
    assert queued_audio.status_code == 202
    pending_job_pk = queued_audio.json()["analysis_id"]

    contact = _identity(client, headers, kind="TRUSTED_CONTACT", label="Director office", identifier="+1 555 010 0123")
    pk = contact["identity"]["id"]

    uncompleted = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Director",
            "channel": "VIDEO_CALL",
            "request_text": "Please approve this transfer.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": pk,
            "audio_job_id": pending_job_pk,
        },
    )
    assert uncompleted.status_code == 422

    wrong_type = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Director",
            "channel": "VIDEO_CALL",
            "request_text": "Please approve this transfer.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": pk,
            "audio_job_id": video_pk,
        },
    )
    assert wrong_type.status_code == 422

    # A different user's job cannot be linked.
    _, other_job = submit_and_run(client, other["headers"], "VIDEO", FIXTURE_VIDEO_MANIPULATED)
    foreign = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={
            "claimed_identity": "Director",
            "channel": "VIDEO_CALL",
            "request_text": "Please approve this transfer.",
            "verification_method": "CHALLENGE_RESPONSE",
            "trusted_identity_id": pk,
            "video_job_id": other_job["id"],
        },
    )
    assert foreign.status_code == 404

    session = _session(client, headers, pk, method="CHALLENGE_RESPONSE", video_job_id=video_pk)
    assert session["media_findings"]["video"]["classification"] == "SUSPICIOUS"
    assert session["media_findings"]["video"]["job_id"] == video_job["job_id"]
    assert session["media_findings"]["audio"]["classification"] == "NOT_AVAILABLE"
    # Media suspicion does not verify or fail identity by itself.
    assert session["identity_status"] == "PENDING"
    assert "DO_NOT_ACCEPT_MEDIA_AS_PROOF" in session["recommended_action"]
    assert "ESCALATE_SECURITY_REVIEW" in session["recommended_action"]
    assert "DO_NOT_ACT_ON_REQUEST_YET" in session["recommended_action"]

    confirmed = client.post(
        f"/api/v1/verification/{session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CHALLENGE", "code": session["challenge"]["code"]},
    )
    assert confirmed.status_code == 200
    verified = confirmed.json()
    assert verified["status"] == "VERIFIED"
    # Verified identity does not overwrite the suspicious media finding.
    assert verified["media_findings"]["video"]["classification"] == "SUSPICIOUS"
    assert "FOLLOW_ORGANIZATION_APPROVAL_PROCESS" in verified["recommended_action"]
    assert "DO_NOT_ACCEPT_MEDIA_AS_PROOF" in verified["recommended_action"]
    assert "ESCALATE_SECURITY_REVIEW" in verified["recommended_action"]

    report = client.get(f"/api/v1/reports/{session['report_id']}", headers=headers)
    assert report.status_code == 200, report.text
    snapshot = report.json()
    assert snapshot["kind"] == "VERIFICATION"
    assert snapshot["audio_findings"] is None
    assert snapshot["video_findings"]["classification"] == "SUSPICIOUS"
    assert snapshot["media_findings"] == {"audio": "NOT_AVAILABLE", "video": "SUSPICIOUS"}
    assert snapshot["verification"]["status"] == "VERIFIED"
    assert snapshot["verification"]["linked_video_job_id"] == video_job["job_id"]
    assert any(ref["type"] == "VIDEO_FRAME" for ref in snapshot["evidence_references"])
    for forbidden in ("combined_score", "merged_score", "trust_score"):
        assert forbidden not in json.dumps(snapshot).lower()

    pdf = client.get(f"/api/v1/reports/{session['report_id']}/pdf", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-") and len(pdf.content) > 8000

    # Other users cannot read the session, report, or identity, and pending identities cannot be deleted.
    assert client.get(f"/api/v1/verification/{session['id']}", headers=other["headers"]).status_code == 404
    assert client.post(f"/api/v1/verification/{session['id']}/events", headers=other["headers"], json={"event_type": "CONFIRM_CHALLENGE", "code": "X"}).status_code == 404
    assert client.get(f"/api/v1/reports/{session['report_id']}", headers=other["headers"]).status_code == 404

    pending_session = _session(client, headers, pk, method="CHALLENGE_RESPONSE")
    assert pending_session["status"] == "PENDING"
    blocked_delete = client.delete(f"/api/v1/verification/identities/{pk}", headers=headers)
    assert blocked_delete.status_code == 409
    # After resolving the pending session, the trusted identity can be deleted.
    resolved = client.post(
        f"/api/v1/verification/{pending_session['id']}/events",
        headers=headers,
        json={"event_type": "CONFIRM_CHALLENGE", "code": pending_session["challenge"]["code"]},
    )
    assert resolved.status_code == 200
    assert client.delete(f"/api/v1/verification/identities/{pk}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/verification/identities", headers=headers).json()["count"] == 0


def test_verification_request_validation_and_listing(client):
    user = register_user(client, prefix="verval")
    headers = user["headers"]
    contact = _identity(client, headers, kind="TRUSTED_CONTACT", label="Office", identifier="+1 555 010 0111")
    pk = contact["identity"]["id"]

    empty_claim = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={"claimed_identity": "   ", "channel": "EMAIL", "request_text": "hello", "verification_method": "CHALLENGE_RESPONSE", "trusted_identity_id": pk},
    )
    assert empty_claim.status_code == 422
    bad_channel = client.post(
        "/api/v1/verification/sessions",
        headers=headers,
        json={"claimed_identity": "Someone", "channel": "FAX", "request_text": "hello", "verification_method": "CHALLENGE_RESPONSE", "trusted_identity_id": pk},
    )
    assert bad_channel.status_code == 422
    bad_event = client.post("/api/v1/verification/999999/events", headers=headers, json={"event_type": "CONFIRM_CHALLENGE", "code": "ABC"})
    assert bad_event.status_code == 404

    session = _session(client, headers, pk, method="CHALLENGE_RESPONSE")
    unsupported = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "MARK_VERIFIED"})
    assert unsupported.status_code == 422
    wrong_method_event = client.post(f"/api/v1/verification/{session['id']}/events", headers=headers, json={"event_type": "CONFIRM_CALLBACK", "reference": "x", "outcome": "confirmed", "attested": True})
    assert wrong_method_event.status_code == 409

    listed = client.get("/api/v1/verification/sessions", headers=headers)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["session_id"] == session["session_id"]
    assert items[0]["status"] == "PENDING"
    assert items[0]["report_id"]
    assert "challenge" not in items[0]  # one-time challenge is only in the session detail

    audit = client.get("/api/v1/auth/audit", headers=headers)
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert "verification.identity_registered" in actions
    assert "verification.session_created" in actions

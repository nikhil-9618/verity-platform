from __future__ import annotations

from app.services.communication_rules import assess_request, recommended_actions


def test_assess_request_detects_urgent_payment_pattern_as_explainable_rules():
    text = (
        "This is urgent. Please transfer the payment today to the new bank details "
        "and keep this confidential. Do not tell anyone."
    )
    result = assess_request(text)
    indicators = result["indicators"]
    for code in ("URGENT_PAYMENT", "UNUSUAL_REQUEST", "URGENCY_PRESSURE", "SECRECY_REQUEST", "NEW_PAYMENT_DETAILS"):
        assert code in indicators
    assert "AUTHORITY_CLAIM" not in indicators
    assert "SENSITIVE_INFORMATION_REQUEST" not in indicators
    for detail in result["details"]:
        assert detail["rule_based"] is True
        assert detail["explanation"]
        assert detail["code"] in indicators
        assert detail["severity"] in ("low", "medium", "high")
    assert "not a statistically validated probability" in result["note"]


def test_assess_request_sensitive_information_and_authority():
    result = assess_request("IT support here. Please share your password and the one-time code immediately.")
    assert "SENSITIVE_INFORMATION_REQUEST" in result["indicators"]
    assert "AUTHORITY_CLAIM" in result["indicators"]
    assert "URGENCY_PRESSURE" in result["indicators"]
    assert result["context"]["sensitive_request"] is True


def test_assess_request_empty_and_benign():
    empty = assess_request("")
    assert empty["indicators"] == []
    assert "No request text" in empty["note"]
    benign = assess_request("Hi, can we move the team meeting to Thursday afternoon?")
    assert benign["indicators"] == []


def test_recommended_actions_keep_media_and_identity_separate():
    indicators = ["URGENT_PAYMENT", "NEW_PAYMENT_DETAILS", "URGENCY_PRESSURE", "SECRECY_REQUEST"]

    # Pending identity + inconclusive audio + suspicious video.
    actions = recommended_actions(indicators, "urgent payment", "PENDING", "INCONCLUSIVE", "SUSPICIOUS")
    assert actions[0] == "DO_NOT_TRANSFER_FUNDS"
    assert "VERIFY_USING_TRUSTED_CHANNEL" in actions
    assert "DO_NOT_ACT_ON_REQUEST_YET" in actions
    assert "DO_NOT_ACCEPT_MEDIA_AS_PROOF" in actions
    assert "TREAT_MEDIA_AS_INCONCLUSIVE" in actions
    assert "ESCALATE_SECURITY_REVIEW" in actions

    # Verified identity does not erase suspicious media.
    verified = recommended_actions(indicators, "urgent payment", "VERIFIED", "GENUINE", "SUSPICIOUS")
    assert "FOLLOW_ORGANIZATION_APPROVAL_PROCESS" in verified
    assert "DO_NOT_ACCEPT_MEDIA_AS_PROOF" in verified
    assert "ESCALATE_SECURITY_REVIEW" in verified
    assert "DO_NOT_TRANSFER_FUNDS" not in verified

    # Failed identity gives a stop action.
    failed = recommended_actions([], "", "FAILED", "GENUINE", "NOT_AVAILABLE")
    assert "DO_NOT_ACT_ON_REQUEST" in failed

"""Explainable rules for suspicious communication requests.

Indicators are deterministic pattern matches. They are NOT a statistical fraud
probability and must never be presented as one.
"""
from __future__ import annotations

import re
from typing import Any

INDICATOR_TITLES = {
    "URGENT_PAYMENT": "Urgent payment request",
    "UNUSUAL_REQUEST": "Unusual or high-risk request pattern",
    "SENSITIVE_INFORMATION_REQUEST": "Sensitive information requested",
    "URGENCY_PRESSURE": "Urgency or pressure language",
    "SECRECY_REQUEST": "Secrecy requested",
    "AUTHORITY_CLAIM": "Authority or role claim",
    "NEW_PAYMENT_DETAILS": "Changed payment details mentioned",
}

PAYMENT_PATTERNS = [
    r"payment", r"pay", r"paid", r"transfer", r"wire", r"remittance", r"invoice",
    r"funds", r"money", r"bank account", r"bank details", r"bank transfer", r"deposit",
]
URGENCY_PATTERNS = [
    r"urgent", r"urgently", r"immediately", r"right now", r"asap", r"as soon as possible",
    r"today", r"before end of day", r"end of day", r"deadline", r"quickly", r"without delay",
    r"last chance", r"act now", r"no time",
]
UNUSUAL_METHOD_PATTERNS = [
    r"gift cards?", r"itunes cards?", r"prepaid cards?", r"cryptocurrency", r"crypto",
    r"bitcoin", r"ethereum", r"western union", r"moneygram", r"wire transfer",
    r"new bank details", r"new account details", r"changed bank account", r"new account number",
    r"change of bank details", r"updated bank details", r"updated payment details",
    r"different account",
]
SENSITIVE_PATTERNS = [
    r"passwords?", r"passcodes?", r"otp", r"one[- ]time code", r"verification codes?",
    r"security codes?", r"\bpin\b", r"ssn", r"social security number", r"passport number",
    r"drivers? licen[cs]e", r"date of birth", r"credit card number", r"card number", r"cvv",
    r"confidential documents?", r"classified documents?", r"tax return", r"medical records?",
    r"security questions?", r"private key", r"seed phrase", r"bank statements?",
]
REQUEST_VERB_PATTERNS = [
    r"send", r"share", r"provide", r"give", r"tell", r"confirm", r"disclose", r"forward",
    r"upload", r"read", r"reply with", r"enter", r"transfer", r"pay",
]
SECRECY_PATTERNS = [
    r"keep this between us", r"keep this confidential", r"do not tell", r"don't tell",
    r"do not inform", r"don't inform", r"do not discuss", r"don't discuss", r"keep it secret",
    r"between you and me", r"no one else needs to know", r"delete this message",
]
AUTHORITY_PATTERNS = [
    r"\bceo\b", r"chief executive", r"your boss", r"your manager", r"management",
    r"it department", r"it support", r"help desk", r"bank security", r"fraud department",
    r"police", r"government", r"tax office", r"internal audit", r"compliance officer",
]
PRESSURE_PATTERNS = [
    r"account will be suspended", r"account will be closed", r"account blocked",
    r"legal action", r"police report", r"lose access", r"disciplinary action",
    r"urgent action required",
]
NEW_PAYMENT_PATTERNS = [
    r"new bank details", r"changed bank details", r"change of bank details",
    r"new account number", r"updated bank details", r"new payment details",
    r"updated payment details", r"different account",
]


def _matches(patterns: list[str], text: str) -> list[str]:
    found: list[str] = []
    for pattern in patterns:
        for match in re.finditer(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", text):
            term = match.group(0).strip()
            if term and term not in found:
                found.append(term)
    return found


def assess_request(text: str | None) -> dict[str, Any]:
    """Return indicator codes, explainable details and context flags."""
    raw = (text or "").strip()
    text_l = raw.lower()
    if not text_l:
        return {
            "indicators": [],
            "details": [],
            "context": {"payment_request": False, "sensitive_request": False, "authority_claim": False},
            "note": "No request text was provided. No request indicators were assessed.",
        }

    payment = _matches(PAYMENT_PATTERNS, text_l)
    urgency = _matches(URGENCY_PATTERNS, text_l)
    unusual_methods = _matches(UNUSUAL_METHOD_PATTERNS, text_l)
    sensitive = _matches(SENSITIVE_PATTERNS, text_l)
    verbs = _matches(REQUEST_VERB_PATTERNS, text_l)
    secrecy = _matches(SECRECY_PATTERNS, text_l)
    authority = _matches(AUTHORITY_PATTERNS, text_l)
    pressure = _matches(PRESSURE_PATTERNS, text_l)
    new_payment = _matches(NEW_PAYMENT_PATTERNS, text_l)

    indicators: list[str] = []
    details: list[dict[str, Any]] = []

    def add(code: str, severity: str, explanation: str, terms: list[str]) -> None:
        if code not in indicators:
            indicators.append(code)
            details.append(
                {
                    "code": code,
                    "title": INDICATOR_TITLES[code],
                    "severity": severity,
                    "explanation": explanation,
                    "matched_terms": terms[:8],
                    "rule_based": True,
                }
            )

    payment_request = bool(payment)
    sensitive_request = bool(sensitive) and bool(verbs)
    authority_claim = bool(authority)

    if payment and urgency:
        add(
            "URGENT_PAYMENT",
            "high",
            "The message combines a payment or money-transfer request with time pressure. This is a classic social-engineering pattern. It is a heuristic indicator, not a probability of fraud.",
            sorted(set(payment[:4] + urgency[:4])),
        )

    unusual_reasons: list[str] = []
    unusual_terms: list[str] = []
    if unusual_methods:
        unusual_reasons.append("it mentions an unusual or hard-to-reverse payment method or changed payment route")
        unusual_terms += unusual_methods
    if secrecy:
        unusual_reasons.append("it asks the recipient to keep the request secret")
        unusual_terms += secrecy
    if authority_claim and (payment_request or sensitive_request):
        unusual_reasons.append("it claims authority while asking for money or sensitive information")
        unusual_terms += authority
    if payment and urgency:
        unusual_reasons.append("it combines a payment instruction with pressure")
    if pressure:
        unusual_reasons.append("it uses threats or account-loss pressure")
        unusual_terms += pressure
    if unusual_reasons:
        add(
            "UNUSUAL_REQUEST",
            "high" if (unusual_methods or secrecy or new_payment) else "medium",
            "Unusual request pattern: " + "; ".join(unusual_reasons) + ". Context matters; review the request before acting.",
            list(dict.fromkeys(unusual_terms))[:8],
        )

    if sensitive_request:
        add(
            "SENSITIVE_INFORMATION_REQUEST",
            "high",
            "The message asks the recipient to send, share or confirm sensitive information. Legitimate organizations normally do not request passwords, one-time codes or documents this way.",
            list(dict.fromkeys(sensitive + verbs))[:8],
        )

    if urgency:
        add(
            "URGENCY_PRESSURE",
            "medium",
            "The message uses urgency or deadline language. Urgency alone is common in normal messages, but it is frequently used to reduce time for verification.",
            urgency[:8],
        )

    if secrecy:
        add(
            "SECRECY_REQUEST",
            "high",
            "The message asks for secrecy or asks the recipient not to tell others. This removes the normal oversight that protects against impersonation.",
            secrecy[:8],
        )

    if authority_claim:
        add(
            "AUTHORITY_CLAIM",
            "medium",
            "The message claims a role or authority (for example a manager, IT desk, bank or police). Authority claims do not verify identity and should be checked through an independent channel.",
            authority[:8],
        )

    if new_payment:
        add(
            "NEW_PAYMENT_DETAILS",
            "high",
            "The message refers to new, changed or updated payment details. Always verify a change of bank details using a known phone number, never with the contact details in the message.",
            new_payment[:8],
        )

    if pressure:
        add(
            "UNUSUAL_REQUEST",
            "high" if "UNUSUAL_REQUEST" not in indicators else "high",
            "The message uses threats or account-loss pressure, which is a social-engineering indicator.",
            pressure[:8],
        )
        if "UNUSUAL_REQUEST" not in indicators:
            details.append(
                {
                    "code": "UNUSUAL_REQUEST",
                    "title": INDICATOR_TITLES["UNUSUAL_REQUEST"],
                    "severity": "high",
                    "explanation": "The message uses threats or pressure to force a quick decision.",
                    "matched_terms": pressure[:8],
                    "rule_based": True,
                }
            )
            indicators.append("UNUSUAL_REQUEST")

    return {
        "indicators": indicators,
        "details": details,
        "context": {
            "payment_request": payment_request,
            "sensitive_request": sensitive_request,
            "authority_claim": authority_claim,
        },
        "note": "Indicators are explainable rules, not a statistically validated probability of fraud.",
    }


def recommended_actions(
    indicators: list[str],
    request_text: str,
    identity_status: str,
    audio_classification: str | None,
    video_classification: str | None,
) -> list[str]:
    """Derive ordered security actions from separate, explainable findings."""
    text_l = (request_text or "").lower()
    assessment = assess_request(request_text)
    context = assessment["context"]
    payment_request = bool(context.get("payment_request")) or "URGENT_PAYMENT" in indicators or "NEW_PAYMENT_DETAILS" in indicators
    sensitive_request = "SENSITIVE_INFORMATION_REQUEST" in indicators
    verified = identity_status == "VERIFIED"

    actions: list[str] = []

    def add(action: str) -> None:
        if action not in actions:
            actions.append(action)

    if verified:
        if payment_request or sensitive_request:
            add("FOLLOW_ORGANIZATION_APPROVAL_PROCESS")
    else:
        if payment_request:
            add("DO_NOT_TRANSFER_FUNDS")
        if sensitive_request:
            add("DO_NOT_SHARE_SENSITIVE_INFORMATION")
        add("VERIFY_USING_TRUSTED_CHANNEL")
        add("DO_NOT_ACT_ON_REQUEST_YET")
        if identity_status in ("FAILED", "EXPIRED"):
            add("DO_NOT_ACT_ON_REQUEST")

    has_suspicious_media = "SUSPICIOUS" in (audio_classification, video_classification)
    has_inconclusive_media = "INCONCLUSIVE" in (audio_classification, video_classification)
    if has_suspicious_media:
        add("DO_NOT_ACCEPT_MEDIA_AS_PROOF")
        add("ESCALATE_SECURITY_REVIEW")
    if has_inconclusive_media:
        add("TREAT_MEDIA_AS_INCONCLUSIVE")

    if verified and has_suspicious_media:
        add("ESCALATE_SECURITY_REVIEW")
    if verified and not has_suspicious_media and not indicators and not has_inconclusive_media:
        add("PROCEED_WITH_NORMAL_CAUTION")
    if verified and (indicators or payment_request or sensitive_request) and not has_suspicious_media:
        add("PROCEED_WITH_NORMAL_CAUTION")
    if not actions:
        add("PROCEED_WITH_NORMAL_CAUTION")
    return actions


VERIFICATION_LIMITATIONS = [
    "Identity verification is only as trustworthy as the independent channel and the person who operates it.",
    "Voice similarity and face presence do not prove identity. A synthetic or genuine-looking video does not establish authorization.",
    "The system records your confirmation for callback, challenge and registered-identity steps. It does not itself place calls or contact third parties.",
    "Request indicators are deterministic, explainable rules. They are not a statistically validated probability of fraud.",
    "Media authenticity findings and identity verification are separate. A verified identity does not make suspicious media genuine, and genuine media does not verify identity.",
]

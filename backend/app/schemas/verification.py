from __future__ import annotations

from pydantic import BaseModel, Field


class TrustedIdentityCreate(BaseModel):
    kind: str = Field(min_length=4, max_length=32)
    label: str = Field(min_length=1, max_length=120)
    identifier: str = Field(min_length=1, max_length=255)


class VerificationSessionCreate(BaseModel):
    claimed_identity: str = Field(min_length=1, max_length=160)
    channel: str = Field(min_length=2, max_length=32)
    request_text: str = Field(default="", max_length=5000)
    verification_method: str = Field(min_length=4, max_length=32)
    trusted_identity_id: int = Field(gt=0)
    audio_job_id: int | None = Field(default=None, gt=0)
    video_job_id: int | None = Field(default=None, gt=0)
    # MANUAL keeps the copy-and-deliver fallback; EMAIL sends to the registered contact.
    challenge_delivery: str = Field(default="MANUAL", max_length=16)


class VerificationEventRequest(BaseModel):
    event_type: str = Field(min_length=4, max_length=48)
    code: str | None = Field(default=None, max_length=64)
    reference: str | None = Field(default=None, max_length=64)
    outcome: str | None = Field(default=None, max_length=32)
    attested: bool | None = None
    enrollment_code: str | None = Field(default=None, max_length=64)

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)


class EmailOnlyRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    new_password: str = Field(min_length=12, max_length=128)


class AccountActiveRequest(BaseModel):
    is_active: bool


class ChallengeDeliveryRequest(BaseModel):
    channel: str = Field(default="EMAIL", min_length=4, max_length=16)

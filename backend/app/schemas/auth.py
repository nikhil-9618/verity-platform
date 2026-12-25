from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class CodeCheckRequest(BaseModel):
    code: str = Field(min_length=4, max_length=4, pattern=r"^[A-Za-z0-9]{4}$")


class CodeLoginRequest(CodeCheckRequest):
    password: str = Field(min_length=1, max_length=128)


class CodeRegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=4, max_length=4, pattern=r"^[A-Za-z0-9]{4}$")
    password: str = Field(min_length=7, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class RoleUpdateRequest(BaseModel):
    role: str = Field(min_length=4, max_length=16)

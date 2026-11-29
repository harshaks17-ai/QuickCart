from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.common import (
    CamelBase,
    EMAIL_RE,
    NAME_RE,
    ORMBase,
    validate_password_strength,
    validate_phone,
)


class SignupRequest(CamelBase):
    full_name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=15)
    # the same regex every other email field in the app uses (admin creator,
    # staff creation) — EmailStr rejects reserved test domains users choose
    email: str | None = Field(default=None, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if not v or not v.strip():
            return None
        if not EMAIL_RE.match(v.strip()):
            raise ValueError("Enter a valid email address.")
        return v.strip().lower()

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not NAME_RE.match(v):
            raise ValueError("Name contains invalid characters.")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return validate_phone(v)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return validate_password_strength(v)


class LoginRequest(CamelBase):
    identifier: str = Field(min_length=3, max_length=255, description="Email or mobile number")
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(CamelBase):
    refresh_token: str = Field(min_length=10, max_length=4096)


class OtpRequestIn(CamelBase):
    phone: str = Field(min_length=10, max_length=15)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return validate_phone(v)


class OtpRequestOut(CamelBase):
    sent: bool = True
    expires_in: int
    phone_masked: str
    dev_code: str | None = None


class OtpVerifyIn(CamelBase):
    phone: str = Field(min_length=10, max_length=15)
    code: str = Field(min_length=4, max_length=8, pattern="^[0-9]+$")

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return validate_phone(v)


class ProviderTokenIn(CamelBase):
    id_token: str = Field(min_length=20, max_length=4096)


class LogoutRequest(CamelBase):
    refresh_token: str | None = Field(default=None, max_length=4096)


class UserOut(ORMBase):
    id: str
    role: str
    email: str | None
    phone: str | None
    full_name: str
    is_active: bool
    branch_id: str | None
    branch_name: str | None = None
    store_name: str | None = None
    created_at: datetime | None = None


class TokenResponse(CamelBase):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
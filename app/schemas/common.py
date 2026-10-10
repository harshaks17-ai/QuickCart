from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

PHONE_RE = re.compile(r"^[6-9]\d{9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
NAME_RE = re.compile(r"^[A-Za-z0-9 .'\-]{2,80}$")


class CamelBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")


def validate_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v or "")
    if len(digits) == 10 and PHONE_RE.match(digits):
        return digits
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
        if PHONE_RE.match(digits):
            return digits
    raise ValueError("Enter a valid 10 digit Indian mobile number.")


def validate_password_strength(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if len(v) > 128:
        raise ValueError("Password is too long.")
    if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
        raise ValueError("Password must contain letters and numbers.")
    return v


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel):
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
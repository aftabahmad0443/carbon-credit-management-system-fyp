"""Pydantic models for authentication and user profile requests.

The previously defined request models are preserved and extended with the
validation the original definitions were missing (real email check, password
rules, field length limits).
"""

from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator
MIN_PASSWORD_LENGTH = 8
class SendOTPRequest(BaseModel):
    email: EmailStr
class VerifyOTPRequest(BaseModel):
    email: EmailStr
    token: str = Field(min_length=4, max_length=12)

class CompleteProfileRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=1, max_length=32)
    district: str = Field(min_length=1, max_length=80)
    province: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password(value)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

class SignupModel(BaseModel):
    """Registration request (existing endpoint: POST /auth/signup)."""

    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)
    full_name: str = Field(default="", max_length=120)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password(value)

class LoginModel(BaseModel):
    """Login request (existing endpoint: POST /auth/login)."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

class RefreshModel(BaseModel):
    """Optional body form of a refresh request; the cookie is used when absent."""

    refresh_token: Optional[str] = Field(default=None, max_length=4096)

class UpdateProfileModel(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=32)
    district: Optional[str] = Field(default=None, max_length=80)
    province: Optional[str] = Field(default=None, max_length=80)
    organization: Optional[str] = Field(default=None, max_length=160)

class ChangePasswordModel(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password(value)


def validate_password(value: str) -> str:
    """Shared password policy: length plus a letter and a digit."""
    if len(value) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        raise ValueError("Password must contain at least one letter and one digit")
    return value
"""Pydantic models for authentication and company profile requests."""

from __future__ import annotations

from typing import Optional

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
    """Company & representative registration request (POST /auth/signup)."""

    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)
    full_name: str = Field(default="", max_length=120)
    organization: str = Field(default="", max_length=160)
    registration_number: str = Field(default="", max_length=80)
    industry_type: str = Field(default="manufacturing", max_length=60)
    organization_size: str = Field(default="medium", max_length=40)
    province: str = Field(default="punjab", max_length=80)
    district: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=32)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password(value)


class LoginModel(BaseModel):
    """Login request (POST /auth/login)."""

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
    registration_number: Optional[str] = Field(default=None, max_length=80)
    industry_type: Optional[str] = Field(default=None, max_length=60)
    organization_size: Optional[str] = Field(default=None, max_length=40)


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
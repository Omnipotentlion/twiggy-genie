"""Pydantic schemas for S2.2 registration, login, and bearer responses."""

from __future__ import annotations

import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.catalog import AllergenTag

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    """Normalize and validate an email address."""
    normalized = value.strip().lower()
    if not normalized or len(normalized) > 320 or not _EMAIL_RE.match(normalized):
        raise ValueError("Invalid email address format.")
    return normalized


class SignupRequest(BaseModel):
    """User registration payload."""

    email: str
    password: str = Field(min_length=8, max_length=72)
    city: str = Field(min_length=1, max_length=100)
    diet: DietType
    allergens: list[AllergenTag] = Field(default_factory=list)
    delivery_address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: int | None = Field(default=None, ge=0)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("password")
    @classmethod
    def _validate_password_bytes(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes.")
        return v

    @field_validator("city")
    @classmethod
    def _strip_city(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("city cannot be blank.")
        return stripped

    @field_validator("allergens")
    @classmethod
    def _deduplicate_allergens(cls, v: list[AllergenTag]) -> list[AllergenTag]:
        return list(dict.fromkeys(v))


class LoginRequest(BaseModel):
    """User login payload."""

    email: str
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        return normalize_email(v)


class UserPublic(BaseModel):
    """Public user representation (never includes password_hash)."""

    id: uuid.UUID
    email: str | None
    is_eval: bool
    city: str
    delivery_address: str | None
    lat: float | None
    lng: float | None
    diet: DietType
    default_budget: int | None
    allergens: list[str]


class AuthTokenResponse(BaseModel):
    """Bearer access token response."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserPublic


class EvalTokenRequest(BaseModel):
    """Exact S2.3 evaluation-token request contract."""

    diet: DietType
    allergens: list[AllergenTag]
    city: str = Field(min_length=1, max_length=100)
    budget: int | None = Field(default=None, ge=0)

    @field_validator("city")
    @classmethod
    def _normalize_city(cls, v: str) -> str:
        normalized = " ".join(v.split())
        if not normalized:
            raise ValueError("city cannot be empty or whitespace-only.")
        return normalized

    @field_validator("allergens")
    @classmethod
    def _deduplicate_allergens(cls, v: list[AllergenTag]) -> list[AllergenTag]:
        return list(dict.fromkeys(v))

    @field_validator("budget", mode="before")
    @classmethod
    def _reject_bool_budget(cls, v: object) -> object:
        if isinstance(v, bool):
            raise ValueError("budget must be a non-negative integer, not a boolean.")
        return v


class EvalTokenResponse(BaseModel):
    """Exact S2.3 evaluation-token response contract (token only)."""

    token: str


class LogoutResponse(BaseModel):
    """Logout acknowledgement response."""

    status: Literal["logged_out"] = "logged_out"

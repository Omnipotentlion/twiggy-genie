"""Pydantic schemas for S3.2 user profile retrieval and updates."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.schemas.auth import DietType, UserPublic
from app.schemas.catalog import AllergenTag

ProfileOut = UserPublic


class ProfileUpdateRequest(BaseModel):
    """Partial update payload for PATCH /api/me."""

    city: str | None = Field(default=None, min_length=1, max_length=100)
    delivery_address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: DietType | None = None
    allergens: list[AllergenTag] | None = None
    default_budget: int | None = Field(default=None, ge=0)

    @field_validator("city", mode="before")
    @classmethod
    def _validate_city(cls, v: object) -> object:
        if v is None:
            raise ValueError("city cannot be null.")
        if not isinstance(v, str):
            raise ValueError("city must be a string.")
        normalized = " ".join(v.split())
        if not normalized:
            raise ValueError("city cannot be empty or whitespace-only.")
        return normalized

    @field_validator("delivery_address")
    @classmethod
    def _normalize_address(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        return stripped if stripped else None

    @field_validator("diet", mode="before")
    @classmethod
    def _reject_null_diet(cls, v: object) -> object:
        if v is None:
            raise ValueError("diet cannot be null.")
        return v

    @field_validator("allergens", mode="before")
    @classmethod
    def _reject_null_allergens(cls, v: object) -> object:
        if v is None:
            raise ValueError("allergens cannot be null.")
        return v

    @field_validator("allergens")
    @classmethod
    def _deduplicate_allergens(cls, v: list[AllergenTag] | None) -> list[AllergenTag] | None:
        if v is None:
            return None
        return list(dict.fromkeys(v))

    @field_validator("default_budget", mode="before")
    @classmethod
    def _reject_bool_budget(cls, v: object) -> object:
        if isinstance(v, bool):
            raise ValueError("default_budget must be a non-negative integer, not a boolean.")
        return v

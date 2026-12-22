"""User profile service for GET /api/me and PATCH /api/me."""

from __future__ import annotations

from collections.abc import Callable
import uuid
from typing import Any

from fastapi import status
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.profile import ProfileOut, ProfileUpdateRequest
from app.services.auth import to_user_public


class ProfileService:
    """Handles reading and updating the authenticated principal's profile."""

    @staticmethod
    def get_profile(user: User) -> ProfileOut:
        return to_user_public(user)

    @staticmethod
    def update_profile(
        db: Session,
        user: User,
        payload: ProfileUpdateRequest,
        *,
        on_profile_changed: Callable[[Session, uuid.UUID], None] | None = None,
    ) -> ProfileOut:
        fields = payload.model_fields_set
        updates: dict[str, Any] = {}

        if "city" in fields:
            updates["city"] = payload.city
        if "delivery_address" in fields:
            updates["delivery_address"] = payload.delivery_address
        if "diet" in fields:
            updates["diet"] = payload.diet
        if "default_budget" in fields:
            updates["default_budget"] = payload.default_budget

        # Enforce coordinate pair consistency across partial updates
        if "lat" in fields or "lng" in fields:
            next_lat = payload.lat if "lat" in fields else user.lat
            next_lng = payload.lng if "lng" in fields else user.lng
            if (next_lat is None) != (next_lng is None):
                raise AppError(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    ErrorCode.VALIDATION_ERROR,
                    "Both lat and lng must be provided together (or both cleared to null).",
                )
            updates["lat"] = next_lat
            updates["lng"] = next_lng

        allergens = list(payload.allergens) if "allergens" in fields and payload.allergens is not None else None
        if not updates and allergens is None:
            return to_user_public(user)

        updated = UserRepository.update_profile(
            db,
            user,
            updates=updates,
            allergens=allergens,
            on_profile_changed=on_profile_changed,
        )
        return to_user_public(updated)

"""Profile REST router (GET /api/me and PATCH /api/me)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.user import User
from app.schemas.profile import ProfileOut, ProfileUpdateRequest
from app.services.cart import CartService
from app.services.profile import ProfileService

router = APIRouter(prefix="/api", tags=["Profile"])


@router.get(
    "/me",
    response_model=ProfileOut,
    summary="Get the authenticated user's profile and allergen preferences",
)
def get_me(current_user: User = Depends(get_current_user)) -> ProfileOut:
    """Return profile and declared allergens for the authenticated principal."""
    return ProfileService.get_profile(current_user)


@router.patch(
    "/me",
    response_model=ProfileOut,
    summary="Update the authenticated user's profile and allergen preferences",
)
def patch_me(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileOut:
    """Validate and persist partial profile updates for the authenticated principal."""
    return ProfileService.update_profile(
        db,
        current_user,
        payload,
        on_profile_changed=CartService.invalidate_cart_for_profile_change,
    )

"""Deterministic dietary, allergen, and restaurant-availability guardrails."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fastapi import status

from app.core.errors import AppError, ErrorCode

EMPTY_ALLERGEN_WARNING = (
    "No allergens listed in catalog metadata; cross-contact safety is not guaranteed."
)


@dataclass(frozen=True)
class DishValidationResult:
    """Result of validating a dish against user dietary and allergen constraints."""

    warnings: tuple[str, ...]


def validate_dish_for_user(
    *,
    dish_id: str,
    dish_name: str,
    dish_veg_type: str,
    dish_jain_friendly: bool,
    dish_allergens: Iterable[str],
    user_diet: str,
    user_allergens: Iterable[str],
    restaurant_id: str | None = None,
    restaurant_is_open: bool = True,
) -> DishValidationResult:
    """Enforce open status, dietary rules, and declared allergen conflicts.

    An empty `dish_allergens` collection is never treated as proof that a dish
    is allergen-free or cross-contact safe; an explicit warning is returned.
    """
    if not restaurant_is_open:
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.RESTAURANT_CLOSED,
            "This restaurant is currently closed and cannot accept orders.",
            details={"restaurant_id": restaurant_id, "dish_id": dish_id},
        )

    if user_diet == "veg" and dish_veg_type != "veg":
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.DIET_CONFLICT,
            f"Dish '{dish_name}' ({dish_veg_type}) conflicts with your 'veg' dietary preference.",
            details={"dish_id": dish_id, "user_diet": user_diet, "dish_veg_type": dish_veg_type},
        )
    if user_diet == "jain" and (dish_veg_type != "veg" or not dish_jain_friendly):
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.DIET_CONFLICT,
            f"Dish '{dish_name}' is not Jain-friendly.",
            details={
                "dish_id": dish_id,
                "user_diet": user_diet,
                "dish_veg_type": dish_veg_type,
                "jain_friendly": dish_jain_friendly,
            },
        )
    if user_diet == "eggetarian" and dish_veg_type not in ("veg", "egg"):
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.DIET_CONFLICT,
            f"Dish '{dish_name}' ({dish_veg_type}) conflicts with your 'eggetarian' preference.",
            details={"dish_id": dish_id, "user_diet": user_diet, "dish_veg_type": dish_veg_type},
        )

    dish_allergen_set = set(dish_allergens)
    user_allergen_set = set(user_allergens)
    conflicts = sorted(dish_allergen_set & user_allergen_set)
    if conflicts:
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.ALLERGEN_CONFLICT,
            f"Dish '{dish_name}' lists allergen(s) you avoid: {', '.join(conflicts)}.",
            details={"dish_id": dish_id, "conflicting_allergens": conflicts},
        )

    warnings: tuple[str, ...] = ()
    if not dish_allergen_set:
        warnings = (EMPTY_ALLERGEN_WARNING,)
    return DishValidationResult(warnings=warnings)

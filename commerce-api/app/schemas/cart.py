"""Pydantic schemas for S3.4 cart management endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.catalog import RestaurantSummary, VegType


def _reject_bool_int(value: object, field_name: str) -> object:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a positive integer, not a boolean.")
    return value


class AddCartItemRequest(BaseModel):
    """Request payload for POST /api/cart/items."""

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1)
    customizations: dict[str, Any] = Field(default_factory=dict)
    replace_cart: bool = False
    expected_cart_version: int | None = Field(default=None, ge=1)
    expected_restaurant_id: str | None = Field(default=None, min_length=1, max_length=16)

    @field_validator("dish_id")
    @classmethod
    def _strip_dish_id(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("dish_id cannot be blank.")
        return stripped

    @field_validator("expected_restaurant_id")
    @classmethod
    def _strip_expected_restaurant_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            raise ValueError("expected_restaurant_id cannot be blank.")
        return stripped

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, v: object) -> object:
        return _reject_bool_int(v, "quantity")

    @field_validator("expected_cart_version", mode="before")
    @classmethod
    def _validate_expected_cart_version(cls, v: object) -> object:
        if v is None:
            return None
        return _reject_bool_int(v, "expected_cart_version")


class UpdateCartItemRequest(BaseModel):
    """Request payload for PATCH /api/cart/items/{item_id}."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1)

    @field_validator("quantity", mode="before")
    @classmethod
    def _validate_quantity(cls, v: object) -> object:
        return _reject_bool_int(v, "quantity")


class CartItemOut(BaseModel):
    """Public cart line item representation."""

    id: uuid.UUID
    dish_id: str
    dish_name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_metadata_note: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int
    customizations: dict[str, Any]


class CartOut(BaseModel):
    """Public active cart representation.

    When no cart has been created yet, `cart_id` is null and `version` is 0.
    """

    cart_id: uuid.UUID | None
    restaurant: RestaurantSummary | None
    items: list[CartItemOut]
    item_count: int
    item_subtotal_inr: int
    version: int
    saved_budget_inr: int | None
    budget_exceeded: bool
    warnings: list[str]

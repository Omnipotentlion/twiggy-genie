"""Pydantic schemas for S3.5 checkout preview, order placement, tracking, and cancellation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalog import VegType

OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "ORDER_PLACED",
    "ORDER_ACCEPTED",
    "PREPARING",
    "PACKED",
    "READY_FOR_PICKUP",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
    "REJECTED",
    "DELIVERY_FAILED",
]


class OrderPreviewItemOut(BaseModel):
    """Immutable line item summary returned inside checkout preview."""

    dish_id: str
    dish_name: str
    veg_type: VegType
    jain_friendly: bool
    allergens: list[str]
    allergen_metadata_note: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int
    customizations: dict[str, Any]


class OrderPreviewOut(BaseModel):
    """Checkout preview response containing one-time opaque confirmation token."""

    cart_id: uuid.UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    items: list[OrderPreviewItemOut]
    item_count: int
    item_subtotal_inr: int
    delivery_fee_inr: int
    platform_fee_inr: int
    tax_inr: int
    discount_inr: int
    total_inr: int
    eta_minutes: int
    eta_is_approximate: bool
    eta_note: str
    delivery_address: str | None
    saved_budget_inr: int | None
    budget_exceeded: bool
    requires_budget_approval: bool
    requires_high_value_approval: bool
    warnings: list[str]
    confirmation_token: str
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    """Request payload for POST /api/orders."""

    model_config = ConfigDict(extra="forbid")

    confirmation_token: str | None = Field(default=None, max_length=256)
    budget_approved: bool = False
    high_value_approved: bool = False


class CancelOrderRequest(BaseModel):
    """Optional request payload for POST /api/orders/{order_id}/cancel."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)


class TransitionOrderStatusRequest(BaseModel):
    """Authenticated operator request payload to advance an order lifecycle state."""

    model_config = ConfigDict(extra="forbid")

    status: OrderStatus
    note: str | None = Field(default=None, max_length=300)


class OrderItemOut(BaseModel):
    """Immutable line item snapshot on a placed order."""

    id: uuid.UUID
    dish_id: str
    dish_name: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int
    customizations: dict[str, Any]
    veg_type: VegType
    jain_friendly: bool
    allergens: list[str]
    allergen_metadata_note: str


class OrderEventOut(BaseModel):
    """Order status transition event."""

    id: uuid.UUID
    from_status: OrderStatus | None
    to_status: OrderStatus
    note: str | None
    created_at: datetime


class OrderOut(BaseModel):
    """Placed order detail and lifecycle tracking representation.

    Does not fabricate rider details or live GPS coordinates.
    """

    id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    status: OrderStatus
    item_subtotal_inr: int
    delivery_fee_inr: int
    platform_fee_inr: int
    tax_inr: int
    discount_inr: int
    total_inr: int
    eta_minutes: int | None
    eta_is_approximate: bool
    delivery_address: str | None
    diet_snapshot: str
    allergens_snapshot: list[str]
    items: list[OrderItemOut]
    events: list[OrderEventOut]
    allowed_next_statuses: list[OrderStatus] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

"""SQLAlchemy 2.x ORM models for S3.3 commerce tables.

Tables: carts, cart_items, checkout_confirmations, orders, order_items, order_events.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.catalog import ALLERGEN_VOCABULARY
from app.models.user import DIET_VOCABULARY

ORDER_STATUSES: tuple[str, ...] = (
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
)

_ORDER_STATUS_IN_SQL = ", ".join(f"'{s}'" for s in ORDER_STATUSES)
_DIET_IN_SQL = ", ".join(f"'{d}'" for d in DIET_VOCABULARY)
_ALLERGEN_SQL_ARRAY = "ARRAY[" + ", ".join(f"'{a}'" for a in ALLERGEN_VOCABULARY) + "]::text[]"


def canonical_customization_hash(customizations: dict[str, Any] | None) -> str:
    """Compute canonical SHA-256 hex digest of a customization JSON object."""
    canonical = json.dumps(customizations or {}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Cart(Base):
    """Active shopping cart (strictly one per user, bound to at most one restaurant)."""

    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_carts_version_positive"),
        UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    items: Mapped[list["CartItem"]] = relationship(
        "CartItem",
        back_populates="cart",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CartItem(Base):
    """Line item inside a cart with DB-enforced restaurant consistency."""

    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_cart_items_quantity_positive"),
        CheckConstraint(
            "char_length(customization_hash) = 64",
            name="ck_cart_items_custom_hash_len",
        ),
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            ondelete="CASCADE",
            name="fk_cart_items_cart_restaurant",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            ondelete="RESTRICT",
            name="fk_cart_items_dish_restaurant",
        ),
        UniqueConstraint(
            "cart_id",
            "dish_id",
            "customization_hash",
            name="uq_cart_items_cart_dish_custom",
        ),
        Index("ix_cart_items_cart_id", "cart_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    cart_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    restaurant_id: Mapped[str] = mapped_column(String(16), nullable=False)
    dish_id: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    customizations_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    customization_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    cart: Mapped["Cart"] = relationship("Cart", back_populates="items")


class CheckoutConfirmation(Base):
    """Hashed one-time confirmation record bound to user, cart version, and profile hash.

    `id` is the internal database UUID; `token_hash` stores only the SHA-256
    digest of the opaque secret returned to callers (plaintext is never stored).
    `user_id` and `cart_id` use ON DELETE SET NULL so historical orders
    referencing `id` (ON DELETE RESTRICT) remain intact if a user or cart is deleted.
    """

    __tablename__ = "checkout_confirmations"
    __table_args__ = (
        CheckConstraint(
            "char_length(token_hash) = 64",
            name="ck_checkout_confirmations_token_hash_len",
        ),
        CheckConstraint(
            "char_length(profile_hash) = 64",
            name="ck_checkout_confirmations_profile_hash_len",
        ),
        CheckConstraint("cart_version >= 1", name="ck_checkout_confirmations_cart_version"),
        CheckConstraint(
            "snapshot_total_inr >= 0",
            name="ck_checkout_confirmations_total_non_negative",
        ),
        Index("ix_checkout_confirmations_user_cart", "user_id", "cart_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    cart_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("carts.id", ondelete="SET NULL"),
        nullable=True,
    )
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False)
    profile_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requires_budget_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    requires_high_value_approval: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    snapshot_total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Order(Base):
    """Immutable placed order with pricing, restaurant, and dietary snapshots."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_ORDER_STATUS_IN_SQL})",
            name="ck_orders_status",
        ),
        CheckConstraint("item_subtotal_inr >= 0", name="ck_orders_subtotal_non_negative"),
        CheckConstraint("delivery_fee_inr >= 0", name="ck_orders_delivery_fee_non_negative"),
        CheckConstraint("platform_fee_inr >= 0", name="ck_orders_platform_fee_non_negative"),
        CheckConstraint("tax_inr >= 0", name="ck_orders_tax_non_negative"),
        CheckConstraint("discount_inr >= 0", name="ck_orders_discount_non_negative"),
        CheckConstraint("total_inr >= 0", name="ck_orders_total_non_negative"),
        CheckConstraint(
            "total_inr = item_subtotal_inr + delivery_fee_inr + platform_fee_inr + tax_inr - discount_inr",
            name="ck_orders_total_arithmetic",
        ),
        CheckConstraint(
            "eta_minutes IS NULL OR eta_minutes > 0",
            name="ck_orders_eta_positive",
        ),
        CheckConstraint(f"diet_snapshot IN ({_DIET_IN_SQL})", name="ck_orders_diet_snapshot"),
        CheckConstraint(
            f"allergens_snapshot <@ {_ALLERGEN_SQL_ARRAY}",
            name="ck_orders_allergens_snapshot_vocab",
        ),
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index("ix_orders_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    restaurant_name_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    restaurant_city_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("checkout_confirmations.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    item_subtotal_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee_inr: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    platform_fee_inr: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    tax_inr: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    discount_inr: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_minutes: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    eta_is_approximate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    diet_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    allergens_snapshot: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    items: Mapped[list["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        "OrderEvent",
        back_populates="order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class OrderItem(Base):
    """Immutable dish line snapshot belonging to a placed order."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("unit_price_inr >= 0", name="ck_order_items_unit_price_non_negative"),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint(
            "line_total_inr = unit_price_inr * quantity",
            name="ck_order_items_line_total_arithmetic",
        ),
        CheckConstraint(
            "veg_type_snapshot IN ('veg', 'egg', 'nonveg')",
            name="ck_order_items_veg_type_snapshot",
        ),
        CheckConstraint(
            f"allergens_snapshot <@ {_ALLERGEN_SQL_ARRAY}",
            name="ck_order_items_allergens_snapshot_vocab",
        ),
        Index("ix_order_items_order_id", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    dish_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dish_name_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    unit_price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    customizations_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    veg_type_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    jain_friendly_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False)
    allergens_snapshot: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )

    order: Mapped["Order"] = relationship("Order", back_populates="items")


class OrderEvent(Base):
    """Append-only status transition audit event for an order."""

    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_ORDER_STATUS_IN_SQL})",
            name="ck_order_events_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({_ORDER_STATUS_IN_SQL})",
            name="ck_order_events_to_status",
        ),
        Index("ix_order_events_order_created", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    order: Mapped["Order"] = relationship("Order", back_populates="events")

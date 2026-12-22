"""Create S3.3 commerce tables: carts, cart_items, checkout_confirmations, orders, order_items, order_events.

Revision ID: 0003_create_commerce_tables
Revises: 0002_create_user_tables
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_create_commerce_tables"
down_revision: Union[str, None] = "0002_create_user_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORDER_STATUS_SQL = (
    "'PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'"
)
_DIET_SQL = "'veg', 'jain', 'eggetarian', 'nonveg'"
_ALLERGEN_ARRAY_SQL = (
    "ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[]"
)


def upgrade() -> None:
    # Additive composite unique constraint on dishes so cart_items can enforce
    # DB-level restaurant consistency without modifying existing catalog columns/data.
    op.create_unique_constraint(
        "uq_dishes_id_restaurant", "dishes", ["id", "restaurant_id"]
    )

    op.create_table(
        "carts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_carts_version_positive"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_carts_user_id"),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant"),
    )

    op.create_table(
        "cart_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cart_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "customizations_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("customization_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name="ck_cart_items_quantity_positive"),
        sa.CheckConstraint(
            "char_length(customization_hash) = 64",
            name="ck_cart_items_custom_hash_len",
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            ondelete="CASCADE",
            name="fk_cart_items_cart_restaurant",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            ondelete="RESTRICT",
            name="fk_cart_items_dish_restaurant",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "cart_id",
            "dish_id",
            "customization_hash",
            name="uq_cart_items_cart_dish_custom",
        ),
    )
    op.create_index("ix_cart_items_cart_id", "cart_items", ["cart_id"])

    op.create_table(
        "checkout_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cart_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("profile_hash", sa.String(length=64), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column(
            "requires_budget_approval",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column(
            "requires_high_value_approval",
            sa.Boolean(),
            server_default="false",
            nullable=False,
        ),
        sa.Column("snapshot_total_inr", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(token_hash) = 64",
            name="ck_checkout_confirmations_token_hash_len",
        ),
        sa.CheckConstraint(
            "char_length(profile_hash) = 64",
            name="ck_checkout_confirmations_profile_hash_len",
        ),
        sa.CheckConstraint(
            "cart_version >= 1", name="ck_checkout_confirmations_cart_version"
        ),
        sa.CheckConstraint(
            "snapshot_total_inr >= 0",
            name="ck_checkout_confirmations_total_non_negative",
        ),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_checkout_confirmations_token_hash"),
    )
    op.create_index(
        "ix_checkout_confirmations_user_cart",
        "checkout_confirmations",
        ["user_id", "cart_id"],
    )

    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("restaurant_name_snapshot", sa.Text(), nullable=False),
        sa.Column("restaurant_city_snapshot", sa.Text(), nullable=False),
        sa.Column("confirmation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("item_subtotal_inr", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_inr", sa.Integer(), server_default="0", nullable=False),
        sa.Column("platform_fee_inr", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tax_inr", sa.Integer(), server_default="0", nullable=False),
        sa.Column("discount_inr", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_inr", sa.Integer(), nullable=False),
        sa.Column("eta_minutes", sa.SmallInteger(), nullable=True),
        sa.Column(
            "eta_is_approximate", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column("delivery_address", sa.Text(), nullable=True),
        sa.Column("diet_snapshot", sa.String(length=16), nullable=False),
        sa.Column(
            "allergens_snapshot",
            postgresql.ARRAY(sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"status IN ({_ORDER_STATUS_SQL})", name="ck_orders_status"),
        sa.CheckConstraint("item_subtotal_inr >= 0", name="ck_orders_subtotal_non_negative"),
        sa.CheckConstraint("delivery_fee_inr >= 0", name="ck_orders_delivery_fee_non_negative"),
        sa.CheckConstraint("platform_fee_inr >= 0", name="ck_orders_platform_fee_non_negative"),
        sa.CheckConstraint("tax_inr >= 0", name="ck_orders_tax_non_negative"),
        sa.CheckConstraint("discount_inr >= 0", name="ck_orders_discount_non_negative"),
        sa.CheckConstraint("total_inr >= 0", name="ck_orders_total_non_negative"),
        sa.CheckConstraint(
            "total_inr = item_subtotal_inr + delivery_fee_inr + platform_fee_inr + tax_inr - discount_inr",
            name="ck_orders_total_arithmetic",
        ),
        sa.CheckConstraint(
            "eta_minutes IS NULL OR eta_minutes > 0", name="ck_orders_eta_positive"
        ),
        sa.CheckConstraint(f"diet_snapshot IN ({_DIET_SQL})", name="ck_orders_diet_snapshot"),
        sa.CheckConstraint(
            f"allergens_snapshot <@ {_ALLERGEN_ARRAY_SQL}",
            name="ck_orders_allergens_snapshot_vocab",
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id"],
            ["checkout_confirmations.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("confirmation_id", name="uq_orders_confirmation_id"),
    )
    op.create_index("ix_orders_user_created", "orders", ["user_id", "created_at"])
    op.create_index("ix_orders_status", "orders", ["status"])

    op.create_table(
        "order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("dish_name_snapshot", sa.Text(), nullable=False),
        sa.Column("unit_price_inr", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_inr", sa.Integer(), nullable=False),
        sa.Column(
            "customizations_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("veg_type_snapshot", sa.String(length=16), nullable=False),
        sa.Column("jain_friendly_snapshot", sa.Boolean(), nullable=False),
        sa.Column(
            "allergens_snapshot",
            postgresql.ARRAY(sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.CheckConstraint(
            "unit_price_inr >= 0", name="ck_order_items_unit_price_non_negative"
        ),
        sa.CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        sa.CheckConstraint(
            "line_total_inr = unit_price_inr * quantity",
            name="ck_order_items_line_total_arithmetic",
        ),
        sa.CheckConstraint(
            "veg_type_snapshot IN ('veg', 'egg', 'nonveg')",
            name="ck_order_items_veg_type_snapshot",
        ),
        sa.CheckConstraint(
            f"allergens_snapshot <@ {_ALLERGEN_ARRAY_SQL}",
            name="ck_order_items_allergens_snapshot_vocab",
        ),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"])

    op.create_table(
        "order_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=True),
        sa.Column("to_status", sa.String(length=24), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_ORDER_STATUS_SQL})",
            name="ck_order_events_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN ({_ORDER_STATUS_SQL})",
            name="ck_order_events_to_status",
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_order_events_order_created", "order_events", ["order_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_order_events_order_created", table_name="order_events")
    op.drop_table("order_events")

    op.drop_index("ix_order_items_order_id", table_name="order_items")
    op.drop_table("order_items")

    op.drop_index("ix_orders_status", table_name="orders")
    op.drop_index("ix_orders_user_created", table_name="orders")
    op.drop_table("orders")

    op.drop_index(
        "ix_checkout_confirmations_user_cart", table_name="checkout_confirmations"
    )
    op.drop_table("checkout_confirmations")

    op.drop_index("ix_cart_items_cart_id", table_name="cart_items")
    op.drop_table("cart_items")

    op.drop_table("carts")

    op.drop_constraint("uq_dishes_id_restaurant", "dishes", type_="unique")

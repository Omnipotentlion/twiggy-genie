"""Create S2.1 user and allergen tables: users and user_allergens.

Revision ID: 0002_create_user_tables
Revises: 0001_create_catalog_tables
Create Date: 2026-12-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_create_user_tables"
down_revision: Union[str, None] = "0001_create_catalog_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("is_eval", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("delivery_address", sa.Text(), nullable=True),
        sa.Column("lat", sa.Double(), nullable=True),
        sa.Column("lng", sa.Double(), nullable=True),
        sa.Column("diet", sa.String(length=16), nullable=False),
        sa.Column("default_budget", sa.Integer(), nullable=True),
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
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="ck_users_diet",
        ),
        sa.CheckConstraint(
            "default_budget IS NULL OR default_budget >= 0",
            name="ck_users_default_budget_non_negative",
        ),
        sa.CheckConstraint(
            "lat IS NULL OR (lat BETWEEN -90 AND 90)",
            name="ck_users_lat_range",
        ),
        sa.CheckConstraint(
            "lng IS NULL OR (lng BETWEEN -180 AND 180)",
            name="ck_users_lng_range",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_city", "users", ["city"])
    op.create_index("ix_users_is_eval", "users", ["is_eval"])

    op.create_table(
        "user_allergens",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("allergen", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "allergen IN ('dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut')",
            name="ck_user_allergens_vocab",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "allergen"),
    )


def downgrade() -> None:
    op.drop_table("user_allergens")
    op.drop_index("ix_users_is_eval", table_name="users")
    op.drop_index("ix_users_city", table_name="users")
    op.drop_table("users")

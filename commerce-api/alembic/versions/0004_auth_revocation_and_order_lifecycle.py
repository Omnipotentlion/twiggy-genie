"""Add revoked_tokens table and extend order lifecycle statuses.

Revision ID: 0004_auth_revocation_and_order_lifecycle
Revises: 0003_create_commerce_tables
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_revocation_and_lifecycle"
down_revision: Union[str, None] = "0003_create_commerce_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_STATUS_SQL = (
    "'PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'"
)
_NEW_STATUS_SQL = (
    "'PLACED', 'ACCEPTED', 'ORDER_PLACED', 'ORDER_ACCEPTED', "
    "'PREPARING', 'PACKED', 'READY_FOR_PICKUP', 'OUT_FOR_DELIVERY', "
    "'DELIVERED', 'CANCELLED', 'REJECTED', 'DELIVERY_FAILED'"
)


def upgrade() -> None:
    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_revoked_tokens_user_id", "revoked_tokens", ["user_id"])
    op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"])

    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        f"status IN ({_NEW_STATUS_SQL})",
    )

    op.drop_constraint("ck_order_events_from_status", "order_events", type_="check")
    op.create_check_constraint(
        "ck_order_events_from_status",
        "order_events",
        f"from_status IS NULL OR from_status IN ({_NEW_STATUS_SQL})",
    )

    op.drop_constraint("ck_order_events_to_status", "order_events", type_="check")
    op.create_check_constraint(
        "ck_order_events_to_status",
        "order_events",
        f"to_status IN ({_NEW_STATUS_SQL})",
    )


def downgrade() -> None:
    op.drop_constraint("ck_order_events_to_status", "order_events", type_="check")
    op.create_check_constraint(
        "ck_order_events_to_status",
        "order_events",
        f"to_status IN ({_OLD_STATUS_SQL})",
    )

    op.drop_constraint("ck_order_events_from_status", "order_events", type_="check")
    op.create_check_constraint(
        "ck_order_events_from_status",
        "order_events",
        f"from_status IS NULL OR from_status IN ({_OLD_STATUS_SQL})",
    )

    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        f"status IN ({_OLD_STATUS_SQL})",
    )

    op.drop_index("ix_revoked_tokens_expires_at", table_name="revoked_tokens")
    op.drop_index("ix_revoked_tokens_user_id", table_name="revoked_tokens")
    op.drop_table("revoked_tokens")

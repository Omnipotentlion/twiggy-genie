"""SQLAlchemy 2.x ORM models for S2.1 user and allergen tables."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.catalog import ALLERGEN_VOCABULARY

DIET_VOCABULARY: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
_DIET_IN_SQL = ", ".join(f"'{d}'" for d in DIET_VOCABULARY)
_ALLERGEN_IN_SQL = ", ".join(f"'{a}'" for a in ALLERGEN_VOCABULARY)


class User(Base):
    """Registered or evaluation user profile."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"diet IN ({_DIET_IN_SQL})", name="ck_users_diet"),
        CheckConstraint(
            "default_budget IS NULL OR default_budget >= 0",
            name="ck_users_default_budget_non_negative",
        ),
        CheckConstraint(
            "lat IS NULL OR (lat BETWEEN -90 AND 90)",
            name="ck_users_lat_range",
        ),
        CheckConstraint(
            "lng IS NULL OR (lng BETWEEN -180 AND 180)",
            name="ck_users_lng_range",
        ),
        Index("ix_users_city", "city"),
        Index("ix_users_is_eval", "is_eval"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_eval: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    city: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[float | None] = mapped_column(Double, nullable=True)
    lng: Mapped[float | None] = mapped_column(Double, nullable=True)
    diet: Mapped[str] = mapped_column(String(16), nullable=False)
    default_budget: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    allergens: Mapped[list["UserAllergen"]] = relationship(
        "UserAllergen",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class UserAllergen(Base):
    """Declared allergen preference for a user."""

    __tablename__ = "user_allergens"
    __table_args__ = (
        CheckConstraint(
            f"allergen IN ({_ALLERGEN_IN_SQL})",
            name="ck_user_allergens_vocab",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    allergen: Mapped[str] = mapped_column(String(32), primary_key=True)

    user: Mapped["User"] = relationship("User", back_populates="allergens")


class RevokedToken(Base):
    """Persisted JWT jti revocation list populated on explicit customer logout."""

    __tablename__ = "revoked_tokens"
    __table_args__ = (
        Index("ix_revoked_tokens_user_id", "user_id"),
        Index("ix_revoked_tokens_expires_at", "expires_at"),
    )

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

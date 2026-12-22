"""SQLAlchemy 2.x ORM models for M1 catalog tables only (restaurants, dishes)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

ALLERGEN_VOCABULARY: tuple[str, ...] = (
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
)
_ALLERGEN_SQL_ARRAY = "ARRAY[" + ", ".join(f"'{tag}'" for tag in ALLERGEN_VOCABULARY) + "]::text[]"


class Restaurant(Base):
    """Restaurant catalog record.

    Preserves original IDs (R001-R120), overnight open_hours strings, and
    verbatim merchant descriptions (which may contain untrusted text).
    """

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_restaurants_lat_range"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="ck_restaurants_lng_range"),
        CheckConstraint("rating BETWEEN 0.0 AND 5.0", name="ck_restaurants_rating_range"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band_range"),
        Index("ix_restaurants_city_is_open", "city", "is_open"),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
        Index("ix_restaurants_rating_desc", "rating"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(Text, nullable=False)
    cuisine: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    lat: Mapped[float] = mapped_column(Double, nullable=False)
    lng: Mapped[float] = mapped_column(Double, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    open_hours: Mapped[str] = mapped_column(Text, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_band: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    dishes: Mapped[list["Dish"]] = relationship("Dish", back_populates="restaurant")


class Dish(Base):
    """Dish catalog record.

    Preserves original IDs (D0001-D3000).
    An empty `allergens` array means no allergen was listed — never treat it
    as proof that a dish is allergen-free or cross-contact safe.
    """

    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dishes_spice_level_range"),
        CheckConstraint(
            f"allergens <@ {_ALLERGEN_SQL_ARRAY}",
            name="ck_dishes_allergens_vocab",
        ),
        CheckConstraint("price >= 0", name="ck_dishes_price_non_negative"),
        CheckConstraint("prep_minutes > 0", name="ck_dishes_prep_minutes_positive"),
        CheckConstraint("rating BETWEEN 0.0 AND 5.0", name="ck_dishes_rating_range"),
        CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'",
            name="ck_dishes_jain_must_be_veg",
        ),
        UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant"),
        Index("ix_dishes_restaurant_id", "restaurant_id"),
        Index("ix_dishes_veg_type_jain", "veg_type", "jain_friendly"),
        Index("ix_dishes_price", "price"),
        Index("ix_dishes_allergens_gin", "allergens", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    spice_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)

    restaurant: Mapped["Restaurant"] = relationship("Restaurant", back_populates="dishes")

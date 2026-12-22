"""Parameterized SQLAlchemy 2.x queries for the read-only catalog."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, joinedload

from app.models.catalog import Dish, Restaurant


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards so user text is matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class RestaurantFilter:
    city: str | None = None
    cuisine: str | None = None
    is_open: bool | None = None
    min_rating: Decimal | None = None
    max_rating: Decimal | None = None
    price_band: int | None = None
    search: str | None = None


@dataclass(frozen=True)
class DishFilter:
    veg_type: str | None = None
    jain_friendly: bool | None = None
    min_price: int | None = None
    max_price: int | None = None
    min_rating: Decimal | None = None
    max_rating: Decimal | None = None
    max_spice_level: int | None = None
    exclude_allergen: str | None = None
    search: str | None = None


class CatalogRepository:
    """Read-only repository for restaurants and dishes."""

    @staticmethod
    def ping(db: Session) -> None:
        db.execute(text("SELECT 1"))

    @staticmethod
    def list_restaurants(
        db: Session,
        filters: RestaurantFilter,
        page: int,
        page_size: int,
    ) -> tuple[list[Restaurant], int]:
        conditions = []
        if filters.city is not None:
            conditions.append(func.lower(Restaurant.city) == filters.city.strip().lower())
        if filters.cuisine is not None:
            conditions.append(func.lower(Restaurant.cuisine) == filters.cuisine.strip().lower())
        if filters.is_open is not None:
            conditions.append(Restaurant.is_open.is_(filters.is_open))
        if filters.min_rating is not None:
            conditions.append(Restaurant.rating >= filters.min_rating)
        if filters.max_rating is not None:
            conditions.append(Restaurant.rating <= filters.max_rating)
        if filters.price_band is not None:
            conditions.append(Restaurant.price_band == filters.price_band)
        if filters.search is not None and filters.search.strip():
            pattern = f"%{_escape_like(filters.search.strip())}%"
            conditions.append(
                or_(
                    Restaurant.name.ilike(pattern, escape="\\"),
                    Restaurant.description.ilike(pattern, escape="\\"),
                )
            )

        count_stmt = select(func.count(Restaurant.id)).where(*conditions)
        total = db.scalar(count_stmt) or 0

        offset = (page - 1) * page_size
        rows_stmt = (
            select(Restaurant)
            .where(*conditions)
            .order_by(Restaurant.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(rows_stmt).all())
        return items, total

    @staticmethod
    def get_restaurant(db: Session, restaurant_id: str) -> Restaurant | None:
        return db.get(Restaurant, restaurant_id)

    @staticmethod
    def list_dishes_for_restaurant(
        db: Session,
        restaurant_id: str,
        filters: DishFilter,
        page: int,
        page_size: int,
    ) -> tuple[list[Dish], int]:
        conditions = [Dish.restaurant_id == restaurant_id]
        if filters.veg_type is not None:
            conditions.append(Dish.veg_type == filters.veg_type)
        if filters.jain_friendly is not None:
            conditions.append(Dish.jain_friendly.is_(filters.jain_friendly))
        if filters.min_price is not None:
            conditions.append(Dish.price >= filters.min_price)
        if filters.max_price is not None:
            conditions.append(Dish.price <= filters.max_price)
        if filters.min_rating is not None:
            conditions.append(Dish.rating >= filters.min_rating)
        if filters.max_rating is not None:
            conditions.append(Dish.rating <= filters.max_rating)
        if filters.max_spice_level is not None:
            conditions.append(Dish.spice_level <= filters.max_spice_level)
        if filters.exclude_allergen is not None:
            conditions.append(~Dish.allergens.contains([filters.exclude_allergen]))
        if filters.search is not None and filters.search.strip():
            pattern = f"%{_escape_like(filters.search.strip())}%"
            conditions.append(Dish.name.ilike(pattern, escape="\\"))

        count_stmt = select(func.count(Dish.id)).where(*conditions)
        total = db.scalar(count_stmt) or 0

        offset = (page - 1) * page_size
        rows_stmt = (
            select(Dish)
            .where(*conditions)
            .order_by(Dish.id.asc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(rows_stmt).all())
        return items, total

    @staticmethod
    def get_dish_with_restaurant(db: Session, dish_id: str) -> Dish | None:
        stmt = (
            select(Dish)
            .options(joinedload(Dish.restaurant))
            .where(Dish.id == dish_id)
        )
        return db.scalars(stmt).first()

"""Service layer for M1.2 read-only catalog endpoints."""

from __future__ import annotations

import math

from fastapi import HTTPException, status

from app.models.catalog import Dish, Restaurant
from app.repositories.catalog import CatalogRepository, DishFilter, RestaurantFilter
from app.schemas.catalog import (
    DishDetailOut,
    DishOut,
    PaginatedResponse,
    RestaurantOut,
    RestaurantSummary,
)
from sqlalchemy.orm import Session

_EMPTY_ALLERGEN_NOTE = (
    "No allergens listed in catalog metadata; cross-contact safety is not guaranteed."
)
_LISTED_ALLERGEN_NOTE = (
    "Listed allergens reflect catalog metadata only; cross-contact safety is not guaranteed."
)


def _allergen_note(allergens: list[str]) -> str:
    return _LISTED_ALLERGEN_NOTE if allergens else _EMPTY_ALLERGEN_NOTE


def _total_pages(total: int, page_size: int) -> int:
    return math.ceil(total / page_size) if total > 0 else 0


def _to_dish_out(dish: Dish) -> DishOut:
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,  # type: ignore[arg-type]
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=list(dish.allergens),
        allergen_metadata_note=_allergen_note(dish.allergens),
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
    )


class CatalogService:
    """Orchestrates catalog queries, validation, and response mapping."""

    @staticmethod
    def check_health(db: Session) -> None:
        CatalogRepository.ping(db)

    @staticmethod
    def list_restaurants(
        db: Session,
        filters: RestaurantFilter,
        page: int,
        page_size: int,
    ) -> PaginatedResponse[RestaurantOut]:
        if (
            filters.min_rating is not None
            and filters.max_rating is not None
            and filters.min_rating > filters.max_rating
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="min_rating cannot exceed max_rating.",
            )

        rows, total = CatalogRepository.list_restaurants(db, filters, page, page_size)
        return PaginatedResponse[RestaurantOut](
            items=[RestaurantOut.model_validate(r) for r in rows],
            page=page,
            page_size=page_size,
            total=total,
            total_pages=_total_pages(total, page_size),
        )

    @staticmethod
    def get_restaurant(db: Session, restaurant_id: str) -> RestaurantOut:
        restaurant: Restaurant | None = CatalogRepository.get_restaurant(db, restaurant_id)
        if restaurant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Restaurant '{restaurant_id}' was not found.",
            )
        return RestaurantOut.model_validate(restaurant)

    @staticmethod
    def list_restaurant_dishes(
        db: Session,
        restaurant_id: str,
        filters: DishFilter,
        page: int,
        page_size: int,
    ) -> PaginatedResponse[DishOut]:
        if (
            filters.min_price is not None
            and filters.max_price is not None
            and filters.min_price > filters.max_price
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="min_price cannot exceed max_price.",
            )
        if (
            filters.min_rating is not None
            and filters.max_rating is not None
            and filters.min_rating > filters.max_rating
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="min_rating cannot exceed max_rating.",
            )

        if CatalogRepository.get_restaurant(db, restaurant_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Restaurant '{restaurant_id}' was not found.",
            )

        rows, total = CatalogRepository.list_dishes_for_restaurant(
            db, restaurant_id, filters, page, page_size
        )
        return PaginatedResponse[DishOut](
            items=[_to_dish_out(d) for d in rows],
            page=page,
            page_size=page_size,
            total=total,
            total_pages=_total_pages(total, page_size),
        )

    @staticmethod
    def get_dish(db: Session, dish_id: str) -> DishDetailOut:
        dish = CatalogRepository.get_dish_with_restaurant(db, dish_id)
        if dish is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Dish '{dish_id}' was not found.",
            )
        base = _to_dish_out(dish)
        return DishDetailOut(
            **base.model_dump(),
            restaurant=RestaurantSummary.model_validate(dish.restaurant),
        )

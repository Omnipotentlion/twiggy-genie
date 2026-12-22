"""FastAPI routers for M1.2 read-only catalog endpoints."""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.repositories.catalog import DishFilter, RestaurantFilter
from app.schemas.catalog import (
    AllergenTag,
    DishDetailOut,
    DishOut,
    HealthResponse,
    PaginatedResponse,
    RestaurantOut,
    VegType,
)
from app.services.catalog import CatalogService

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
    tags=["Health"],
    summary="Check API and database health",
)
def health(db: Session = Depends(get_db)) -> HealthResponse | JSONResponse:
    """Verify API readiness and PostgreSQL connectivity without exposing secrets."""
    try:
        CatalogService.check_health(db)
    except (SQLAlchemyError, OSError):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "database": "unreachable"},
        )
    return HealthResponse(status="ok", database="reachable")


@router.get(
    "/api/restaurants",
    response_model=PaginatedResponse[RestaurantOut],
    tags=["Catalog"],
    summary="List restaurants with optional filters and pagination",
)
def list_restaurants(
    city: str | None = Query(default=None, min_length=1),
    cuisine: str | None = Query(default=None, min_length=1),
    is_open: bool | None = Query(default=None),
    min_rating: Decimal | None = Query(default=None, ge=Decimal("0.0"), le=Decimal("5.0")),
    max_rating: Decimal | None = Query(default=None, ge=Decimal("0.0"), le=Decimal("5.0")),
    price_band: int | None = Query(default=None, ge=1, le=4),
    search: str | None = Query(default=None, min_length=1, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RestaurantOut]:
    """Return paginated restaurants matching all supplied filters."""
    filters = RestaurantFilter(
        city=city,
        cuisine=cuisine,
        is_open=is_open,
        min_rating=min_rating,
        max_rating=max_rating,
        price_band=price_band,
        search=search,
    )
    return CatalogService.list_restaurants(db, filters, page, page_size)


@router.get(
    "/api/restaurants/{restaurant_id}",
    response_model=RestaurantOut,
    tags=["Catalog"],
    summary="Get restaurant details by ID",
)
def get_restaurant(
    restaurant_id: str,
    db: Session = Depends(get_db),
) -> RestaurantOut:
    """Return catalog metadata for a single restaurant."""
    return CatalogService.get_restaurant(db, restaurant_id)


@router.get(
    "/api/restaurants/{restaurant_id}/dishes",
    response_model=PaginatedResponse[DishOut],
    tags=["Catalog"],
    summary="List dishes for a restaurant with dietary, allergen, and price filters",
)
def list_restaurant_dishes(
    restaurant_id: str,
    veg_type: VegType | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_rating: Decimal | None = Query(default=None, ge=Decimal("0.0"), le=Decimal("5.0")),
    max_rating: Decimal | None = Query(default=None, ge=Decimal("0.0"), le=Decimal("5.0")),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    allergen: AllergenTag | None = Query(
        default=None,
        description="Exclude dishes that list this allergen in catalog metadata.",
    ),
    search: str | None = Query(default=None, min_length=1, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DishOut]:
    """Return paginated menu dishes for a restaurant."""
    filters = DishFilter(
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        max_rating=max_rating,
        max_spice_level=max_spice_level,
        exclude_allergen=allergen,
        search=search,
    )
    return CatalogService.list_restaurant_dishes(db, restaurant_id, filters, page, page_size)


@router.get(
    "/api/dishes/{dish_id}",
    response_model=DishDetailOut,
    tags=["Catalog"],
    summary="Get dish details and restaurant reference by ID",
)
def get_dish(
    dish_id: str,
    db: Session = Depends(get_db),
) -> DishDetailOut:
    """Return full dish details alongside parent restaurant summary."""
    return CatalogService.get_dish(db, dish_id)

"""Pydantic response schemas for read-only M1.2 catalog endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

VegType = Literal["veg", "egg", "nonveg"]
AllergenTag = Literal[
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
]


class HealthResponse(BaseModel):
    """Health check response without internal connection details."""

    status: Literal["ok", "unavailable"]
    database: Literal["reachable", "unreachable"]


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated response envelope."""

    items: list[T]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class RestaurantOut(BaseModel):
    """Public restaurant catalog representation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: Decimal
    open_hours: str
    is_open: bool
    price_band: int


class RestaurantSummary(BaseModel):
    """Compact restaurant reference embedded in dish detail responses."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    city: str
    cuisine: str
    open_hours: str
    is_open: bool
    rating: Decimal
    price_band: int


class DishOut(BaseModel):
    """Public dish catalog representation.

    An empty `allergens` list means no allergen was listed in source metadata,
    not that the dish is allergen-free or cross-contact safe.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_metadata_note: str
    price: int
    prep_minutes: int
    rating: Decimal


class DishDetailOut(DishOut):
    """Dish detail representation including parent restaurant reference."""

    restaurant: RestaurantSummary

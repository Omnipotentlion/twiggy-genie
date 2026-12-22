"""SQLAlchemy models package."""

from app.models.catalog import ALLERGEN_VOCABULARY, Dish, Restaurant
from app.models.user import DIET_VOCABULARY, User, UserAllergen

__all__ = [
    "ALLERGEN_VOCABULARY",
    "DIET_VOCABULARY",
    "Dish",
    "Restaurant",
    "User",
    "UserAllergen",
]

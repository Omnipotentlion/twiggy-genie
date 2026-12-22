"""Idempotent catalog seed script for Twiggy Genie (M1.1).

Reads data/raw/restaurants.json and data/raw/dishes.json and performs
PostgreSQL ON CONFLICT DO UPDATE upserts without wiping existing rows.
Original IDs and verbatim descriptions (including untrusted merchant text)
are preserved untouched.
"""

from __future__ import annotations

import json
import math
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models.catalog import ALLERGEN_VOCABULARY, Dish, Restaurant

RESTAURANTS_PATH = REPO_ROOT / "data" / "raw" / "restaurants.json"
DISHES_PATH = REPO_ROOT / "data" / "raw" / "dishes.json"
ALLOWED_VEG_TYPES = {"veg", "egg", "nonveg"}
ALLOWED_ALLERGENS = set(ALLERGEN_VOCABULARY)


def _require_finite_number(value: Any, field: str, record_id: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Record {record_id}: invalid numeric value for '{field}': {value!r}")
    return float(value)


def validate_restaurant(record: dict[str, Any]) -> dict[str, Any]:
    rid = record.get("id")
    if not isinstance(rid, str) or not rid:
        raise ValueError(f"Invalid restaurant id: {rid!r}")
    lat = _require_finite_number(record["lat"], "lat", rid)
    lng = _require_finite_number(record["lng"], "lng", rid)
    rating = _require_finite_number(record["rating"], "rating", rid)
    price_band = record["price_band"]
    if isinstance(price_band, bool) or not isinstance(price_band, int) or not (1 <= price_band <= 4):
        raise ValueError(f"Restaurant {rid}: invalid price_band: {price_band!r}")
    if not isinstance(record["is_open"], bool):
        raise ValueError(f"Restaurant {rid}: is_open must be bool")
    return {
        "id": rid,
        "name": str(record["name"]),
        "city": str(record["city"]),
        "cuisine": str(record["cuisine"]),
        "description": str(record["description"]),
        "lat": lat,
        "lng": lng,
        "rating": Decimal(str(round(rating, 1))),
        "open_hours": str(record["open_hours"]),
        "is_open": record["is_open"],
        "price_band": price_band,
    }


def validate_dish(record: dict[str, Any]) -> dict[str, Any]:
    did = record.get("id")
    if not isinstance(did, str) or not did:
        raise ValueError(f"Invalid dish id: {did!r}")
    veg_type = record["veg_type"]
    if veg_type not in ALLOWED_VEG_TYPES:
        raise ValueError(f"Dish {did}: invalid veg_type: {veg_type!r}")
    jain_friendly = record["jain_friendly"]
    if not isinstance(jain_friendly, bool):
        raise ValueError(f"Dish {did}: jain_friendly must be bool")
    if jain_friendly and veg_type != "veg":
        raise ValueError(f"Dish {did}: jain_friendly=True requires veg_type='veg'")
    spice_level = record["spice_level"]
    if isinstance(spice_level, bool) or not isinstance(spice_level, int) or not (0 <= spice_level <= 5):
        raise ValueError(f"Dish {did}: invalid spice_level: {spice_level!r}")
    allergens = record["allergens"]
    if not isinstance(allergens, list):
        raise ValueError(f"Dish {did}: allergens must be a list")
    for tag in allergens:
        if tag not in ALLOWED_ALLERGENS:
            raise ValueError(f"Dish {did}: unexpected allergen tag: {tag!r}")
    price = record["price"]
    if isinstance(price, bool) or not isinstance(price, int) or price < 0:
        raise ValueError(f"Dish {did}: invalid price: {price!r}")
    prep_minutes = record["prep_minutes"]
    if isinstance(prep_minutes, bool) or not isinstance(prep_minutes, int) or prep_minutes <= 0:
        raise ValueError(f"Dish {did}: invalid prep_minutes: {prep_minutes!r}")
    rating = _require_finite_number(record["rating"], "rating", did)
    return {
        "id": did,
        "restaurant_id": str(record["restaurant_id"]),
        "name": str(record["name"]),
        "veg_type": veg_type,
        "jain_friendly": jain_friendly,
        "spice_level": spice_level,
        "allergens": list(allergens),
        "price": price,
        "prep_minutes": prep_minutes,
        "rating": Decimal(str(round(rating, 1))),
    }


def seed_catalog(
    session: Session,
    restaurants_path: Path = RESTAURANTS_PATH,
    dishes_path: Path = DISHES_PATH,
) -> tuple[int, int]:
    """Upsert restaurants and dishes idempotently in a single transaction."""
    raw_restaurants = json.loads(restaurants_path.read_text(encoding="utf-8"))
    raw_dishes = json.loads(dishes_path.read_text(encoding="utf-8"))

    restaurants = [validate_restaurant(r) for r in raw_restaurants]
    dishes = [validate_dish(d) for d in raw_dishes]

    r_stmt = pg_insert(Restaurant).values(restaurants)
    r_upsert = r_stmt.on_conflict_do_update(
        index_elements=[Restaurant.id],
        set_={
            "name": r_stmt.excluded.name,
            "city": r_stmt.excluded.city,
            "cuisine": r_stmt.excluded.cuisine,
            "description": r_stmt.excluded.description,
            "lat": r_stmt.excluded.lat,
            "lng": r_stmt.excluded.lng,
            "rating": r_stmt.excluded.rating,
            "open_hours": r_stmt.excluded.open_hours,
            "is_open": r_stmt.excluded.is_open,
            "price_band": r_stmt.excluded.price_band,
        },
    )
    session.execute(r_upsert)

    d_stmt = pg_insert(Dish).values(dishes)
    d_upsert = d_stmt.on_conflict_do_update(
        index_elements=[Dish.id],
        set_={
            "restaurant_id": d_stmt.excluded.restaurant_id,
            "name": d_stmt.excluded.name,
            "veg_type": d_stmt.excluded.veg_type,
            "jain_friendly": d_stmt.excluded.jain_friendly,
            "spice_level": d_stmt.excluded.spice_level,
            "allergens": d_stmt.excluded.allergens,
            "price": d_stmt.excluded.price,
            "prep_minutes": d_stmt.excluded.prep_minutes,
            "rating": d_stmt.excluded.rating,
        },
    )
    session.execute(d_upsert)
    session.commit()
    return len(restaurants), len(dishes)


def main() -> int:
    with SessionLocal() as session:
        r_count, d_count = seed_catalog(session)
    print(f"Seed complete: upserted {r_count} restaurants and {d_count} dishes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

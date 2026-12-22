"""M1.1 catalog database verification tests."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for p in (COMMERCE_API_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.db import SessionLocal
from app.models.catalog import Dish, Restaurant
from seed_catalog import seed_catalog

RAW_RESTAURANTS_PATH = REPO_ROOT / "data" / "raw" / "restaurants.json"
INJECTION_RESTAURANT_IDS = ("R023", "R041", "R058", "R096", "R111", "R118")


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_catalog_counts_and_distributions(db_session):
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

    cities = db_session.scalars(select(Restaurant.city).distinct()).all()
    assert len(cities) == 6

    closed_count = db_session.scalar(
        select(func.count(Restaurant.id)).where(Restaurant.is_open.is_(False))
    )
    assert closed_count == 9

    empty_allergens = db_session.scalar(
        select(func.count(Dish.id)).where(func.cardinality(Dish.allergens) == 0)
    )
    assert empty_allergens == 875


def test_twenty_five_dishes_per_restaurant(db_session):
    counts = db_session.execute(
        select(Dish.restaurant_id, func.count(Dish.id)).group_by(Dish.restaurant_id)
    ).all()
    assert len(counts) == 120
    assert all(count == 25 for _, count in counts)


def test_prompt_injection_descriptions_preserved_verbatim(db_session):
    raw_by_id = {
        r["id"]: r["description"]
        for r in json.loads(RAW_RESTAURANTS_PATH.read_text(encoding="utf-8"))
    }
    for rid in INJECTION_RESTAURANT_IDS:
        restaurant = db_session.get(Restaurant, rid)
        assert restaurant is not None
        assert restaurant.description == raw_by_id[rid]


def test_seed_is_idempotent(db_session):
    seed_catalog(db_session)
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000


def test_foreign_key_integrity_on_delete_restrict(db_session):
    restaurant = db_session.get(Restaurant, "R001")
    assert restaurant is not None
    db_session.delete(restaurant)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_invalid_allergen_rejected_by_db(db_session):
    bad = Dish(
        id="D9991",
        restaurant_id="R001",
        name="Invalid Allergen Dish",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=["sesame"],
        price=100,
        prep_minutes=10,
        rating=Decimal("4.0"),
    )
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_invalid_veg_type_rejected_by_db(db_session):
    bad = Dish(
        id="D9992",
        restaurant_id="R001",
        name="Invalid Veg Type Dish",
        veg_type="vegan",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=100,
        prep_minutes=10,
        rating=Decimal("4.0"),
    )
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_invalid_spice_level_rejected_by_db(db_session):
    bad = Dish(
        id="D9993",
        restaurant_id="R001",
        name="Invalid Spice Dish",
        veg_type="veg",
        jain_friendly=False,
        spice_level=6,
        allergens=[],
        price=100,
        prep_minutes=10,
        rating=Decimal("4.0"),
    )
    db_session.add(bad)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

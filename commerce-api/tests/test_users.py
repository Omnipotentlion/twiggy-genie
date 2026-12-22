"""S2.1 database model and constraint tests for users and user_allergens."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.db import SessionLocal
from app.models.catalog import Dish, Restaurant
from app.models.user import User, UserAllergen


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_create_valid_user(db_session):
    uid = uuid.uuid4()
    user = User(
        id=uid,
        email=f"diner-{uid}@example.com",
        password_hash="scrypt$placeholder",
        is_eval=False,
        city="Bengaluru",
        delivery_address="Indiranagar, Bengaluru",
        lat=12.9716,
        lng=77.5946,
        diet="veg",
        default_budget=600,
    )
    db_session.add(user)
    db_session.flush()

    fetched = db_session.get(User, uid)
    assert fetched is not None
    assert fetched.city == "Bengaluru"
    assert fetched.diet == "veg"
    assert fetched.default_budget == 600
    assert fetched.created_at.tzinfo is not None
    assert fetched.updated_at.tzinfo is not None


def test_create_multiple_eval_users_with_null_email_and_password(db_session):
    u1 = User(is_eval=True, city="Bengaluru", diet="jain", default_budget=500)
    u2 = User(is_eval=True, city="Mumbai", diet="eggetarian", default_budget=None)
    db_session.add_all([u1, u2])
    db_session.flush()

    assert u1.email is None
    assert u1.password_hash is None
    assert u2.email is None
    assert u1.id != u2.id


def test_reject_duplicate_non_null_email(db_session):
    email = f"dup-{uuid.uuid4()}@example.com"
    u1 = User(email=email, password_hash="hash1", city="Delhi", diet="nonveg")
    u2 = User(email=email, password_hash="hash2", city="Pune", diet="veg")
    db_session.add(u1)
    db_session.flush()

    db_session.add(u2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_reject_invalid_diet(db_session):
    user = User(is_eval=True, city="Chennai", diet="vegan")
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_reject_negative_default_budget(db_session):
    user = User(is_eval=True, city="Hyderabad", diet="veg", default_budget=-100)
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_create_multiple_allergens_for_user(db_session):
    user = User(is_eval=True, city="Bengaluru", diet="veg")
    user.allergens = [
        UserAllergen(allergen="peanut"),
        UserAllergen(allergen="dairy"),
        UserAllergen(allergen="tree_nut"),
    ]
    db_session.add(user)
    db_session.flush()

    rows = db_session.scalars(
        select(UserAllergen.allergen).where(UserAllergen.user_id == user.id)
    ).all()
    assert set(rows) == {"peanut", "dairy", "tree_nut"}


def test_reject_invalid_allergen_tag(db_session):
    user = User(is_eval=True, city="Bengaluru", diet="veg")
    db_session.add(user)
    db_session.flush()

    db_session.add(UserAllergen(user_id=user.id, allergen="sesame"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_prevent_duplicate_allergen_for_same_user(db_session):
    user = User(is_eval=True, city="Bengaluru", diet="veg")
    db_session.add(user)
    db_session.flush()

    db_session.add(UserAllergen(user_id=user.id, allergen="gluten"))
    db_session.flush()

    db_session.add(UserAllergen(user_id=user.id, allergen="gluten"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_cascade_delete_user_removes_allergens(db_session):
    user = User(is_eval=True, city="Pune", diet="veg")
    user.allergens = [
        UserAllergen(allergen="soy"),
        UserAllergen(allergen="egg"),
    ]
    db_session.add(user)
    db_session.flush()
    uid = user.id

    db_session.delete(user)
    db_session.flush()

    remaining = db_session.scalar(
        select(func.count(UserAllergen.allergen)).where(UserAllergen.user_id == uid)
    )
    assert remaining == 0


def test_catalog_tables_remain_intact(db_session):
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

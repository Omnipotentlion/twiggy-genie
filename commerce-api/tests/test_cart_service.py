
"""S3.4.1 cart service tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.db import SessionLocal
from app.core.errors import AppError, ErrorCode
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart
from app.models.user import User, UserAllergen
from app.services.cart import CartService


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _new_user(db, diet="veg", allergens=None):
    user = User(
        is_eval=True,
        city="Bengaluru",
        diet=diet,
        default_budget=500,
    )
    db.add(user)
    db.flush()

    if allergens:
        user.allergens = [
            UserAllergen(allergen=a) for a in allergens
        ]
        db.flush()

    return user


def _open_restaurant_and_dish(db):
    restaurant = db.scalar(
        select(Restaurant)
        .where(Restaurant.is_open.is_(True))
        .order_by(Restaurant.id)
    )
    assert restaurant is not None

    dish = db.scalar(
        select(Dish)
        .where(
            Dish.restaurant_id == restaurant.id,
            Dish.veg_type == "veg",
        )
        .order_by(Dish.id)
    )
    assert dish is not None
    return restaurant, dish


def test_get_or_create_cart_returns_one_cart(db_session):
    user = _new_user(db_session)

    cart1 = CartService.get_or_create_cart(db_session, user)
    db_session.flush()

    cart2 = CartService.get_or_create_cart(db_session, user)

    assert cart1.id == cart2.id
    assert cart2.user_id == user.id
    assert cart2.version == 1


def test_add_item_creates_cart_and_increments_version(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)

    cart = CartService.add_item(
        db_session,
        user,
        dish_id=dish.id,
        quantity=2,
    )

    assert cart.restaurant_id == dish.restaurant_id
    assert cart.version == 2
    assert len(cart.items) == 1
    assert cart.items[0].quantity == 2
    assert cart.items[0].dish_id == dish.id


def test_identical_customizations_merge_quantities(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)

    CartService.add_item(
        db_session, user,
        dish_id=dish.id,
        quantity=1,
        customizations={"spice": "mild"},
    )
    cart = CartService.add_item(
        db_session, user,
        dish_id=dish.id,
        quantity=2,
        customizations={"spice": "mild"},
    )

    assert len(cart.items) == 1
    assert cart.items[0].quantity == 3
    assert cart.version == 3


def test_different_customizations_create_separate_lines(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)

    CartService.add_item(
        db_session, user,
        dish_id=dish.id,
        customizations={"spice": "mild"},
    )
    cart = CartService.add_item(
        db_session, user,
        dish_id=dish.id,
        customizations={"spice": "hot"},
    )

    assert len(cart.items) == 2
    assert cart.version == 3


def test_missing_dish_is_rejected(db_session):
    user = _new_user(db_session)

    with pytest.raises(AppError) as exc:
        CartService.add_item(
            db_session, user,
            dish_id="D9999",
        )

    assert exc.value.code == ErrorCode.NOT_FOUND


def test_invalid_quantity_is_rejected(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)

    with pytest.raises(AppError) as exc:
        CartService.add_item(
            db_session, user,
            dish_id=dish.id,
            quantity=0,
        )

    assert exc.value.code == ErrorCode.VALIDATION_ERROR


def _second_open_restaurant_veg_dish(db, exclude_restaurant_id: str) -> Dish:
    dish = db.scalar(
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.is_open.is_(True),
            Restaurant.id != exclude_restaurant_id,
            Dish.veg_type == "veg",
        )
        .order_by(Restaurant.id, Dish.id)
    )
    assert dish is not None
    return dish


def test_get_cart_does_not_create_db_row(db_session):
    user = _new_user(db_session)
    assert CartService.get_cart(db_session, user) is None
    assert db_session.scalar(select(Cart).where(Cart.user_id == user.id)) is None


def test_update_remove_and_clear_cart_manage_restaurant_and_version(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)

    cart = CartService.add_item(db_session, user, dish_id=dish.id, quantity=1)
    item_id = cart.items[0].id
    assert cart.version == 2

    updated = CartService.update_item_quantity(db_session, user, item_id=item_id, quantity=3)
    assert updated.items[0].quantity == 3
    assert updated.version == 3

    emptied = CartService.remove_item(db_session, user, item_id=item_id)
    assert emptied.items == []
    assert emptied.restaurant_id is None
    assert emptied.version == 4

    CartService.add_item(db_session, user, dish_id=dish.id, quantity=1)
    cleared = CartService.clear_cart(db_session, user)
    assert cleared is not None
    assert cleared.items == []
    assert cleared.restaurant_id is None
    assert cleared.version == 6


def test_closed_restaurant_diet_and_allergen_conflicts_rejected(db_session):
    closed_dish = db_session.scalar(
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.is_open.is_(False), Dish.veg_type == "veg")
    )
    assert closed_dish is not None
    veg_user = _new_user(db_session, diet="veg")
    with pytest.raises(AppError) as closed_exc:
        CartService.add_item(db_session, veg_user, dish_id=closed_dish.id)
    assert closed_exc.value.code == ErrorCode.RESTAURANT_CLOSED

    nonveg_dish = db_session.scalar(
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
    )
    assert nonveg_dish is not None
    with pytest.raises(AppError) as diet_exc:
        CartService.add_item(db_session, veg_user, dish_id=nonveg_dish.id)
    assert diet_exc.value.code == ErrorCode.DIET_CONFLICT

    peanut_dish = db_session.scalar(
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.allergens.contains(["peanut"]),
        )
    )
    assert peanut_dish is not None
    peanut_allergic_user = _new_user(db_session, diet="veg", allergens=["peanut"])
    with pytest.raises(AppError) as allergen_exc:
        CartService.add_item(db_session, peanut_allergic_user, dish_id=peanut_dish.id)
    assert allergen_exc.value.code == ErrorCode.ALLERGEN_CONFLICT


def test_cross_restaurant_conflict_and_explicit_replace(db_session):
    user = _new_user(db_session)
    restaurant_a, dish_a = _open_restaurant_and_dish(db_session)
    dish_b = _second_open_restaurant_veg_dish(db_session, restaurant_a.id)

    cart_a = CartService.add_item(db_session, user, dish_id=dish_a.id, quantity=1)

    with pytest.raises(AppError) as conflict:
        CartService.add_item(db_session, user, dish_id=dish_b.id, quantity=1)
    assert conflict.value.code == ErrorCode.CART_RESTAURANT_CONFLICT
    assert restaurant_a.name in conflict.value.message

    # Missing expected_cart_version / expected_restaurant_id -> CART_CHANGED
    with pytest.raises(AppError) as missing_guard:
        CartService.add_item(
            db_session,
            user,
            dish_id=dish_b.id,
            quantity=2,
            replace_cart=True,
        )
    assert missing_guard.value.code == ErrorCode.CART_CHANGED

    # Stale expected_cart_version -> CART_CHANGED
    with pytest.raises(AppError) as stale_ver:
        CartService.add_item(
            db_session,
            user,
            dish_id=dish_b.id,
            quantity=2,
            replace_cart=True,
            expected_cart_version=cart_a.version + 5,
            expected_restaurant_id=restaurant_a.id,
        )
    assert stale_ver.value.code == ErrorCode.CART_CHANGED

    # Wrong expected_restaurant_id -> CART_CHANGED
    with pytest.raises(AppError) as wrong_rest:
        CartService.add_item(
            db_session,
            user,
            dish_id=dish_b.id,
            quantity=2,
            replace_cart=True,
            expected_cart_version=cart_a.version,
            expected_restaurant_id=dish_b.restaurant_id,
        )
    assert wrong_rest.value.code == ErrorCode.CART_CHANGED

    replaced = CartService.add_item(
        db_session,
        user,
        dish_id=dish_b.id,
        quantity=2,
        replace_cart=True,
        expected_cart_version=cart_a.version,
        expected_restaurant_id=restaurant_a.id,
    )
    assert replaced.restaurant_id == dish_b.restaurant_id
    assert len(replaced.items) == 1
    assert replaced.items[0].dish_id == dish_b.id
    assert replaced.items[0].quantity == 2
    assert replaced.version == 3


@pytest.mark.parametrize(
    "bad_quantity,bad_customizations",
    [
        (True, {}),
        (1, ["not", "a", "dict"]),
        (1, {"x": float("nan")}),
        (1, {"a": {"b": {"c": {"d": {"e": "too-deep"}}}}}),
        (1, {"blob": "x" * 5000}),
    ],
)
def test_invalid_quantity_type_and_customizations_rejected(
    db_session, bad_quantity, bad_customizations
):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)
    with pytest.raises(AppError) as exc:
        CartService.add_item(
            db_session,
            user,
            dish_id=dish.id,
            quantity=bad_quantity,
            customizations=bad_customizations,
        )
    assert exc.value.code == ErrorCode.VALIDATION_ERROR


def test_invalidate_cart_for_profile_change_bumps_version(db_session):
    user = _new_user(db_session)
    _, dish = _open_restaurant_and_dish(db_session)
    cart = CartService.add_item(db_session, user, dish_id=dish.id, quantity=1)
    prev_version = cart.version

    CartService.invalidate_cart_for_profile_change(db_session, user.id)
    db_session.refresh(cart)
    assert cart.version == prev_version + 1

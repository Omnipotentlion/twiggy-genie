"""S3.3 database model, constraint, and migration tests for commerce tables."""

from __future__ import annotations

import hashlib
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.exc import IntegrityError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.db import SessionLocal, engine
from app.models.catalog import Dish, Restaurant
from app.models.commerce import (
    Cart,
    CartItem,
    CheckoutConfirmation,
    Order,
    OrderEvent,
    OrderItem,
    canonical_customization_hash,
)
from app.models.user import User


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _new_user(session, *, city: str = "Bengaluru", diet: str = "veg") -> User:
    u = User(is_eval=True, city=city, diet=diet, default_budget=500)
    session.add(u)
    session.flush()
    return u


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_all_six_commerce_tables_exist():
    tables = set(inspect(engine).get_table_names())
    expected = {
        "carts",
        "cart_items",
        "checkout_confirmations",
        "orders",
        "order_items",
        "order_events",
    }
    assert expected.issubset(tables)


def test_unique_cart_per_user(db_session):
    user = _new_user(db_session)
    c1 = Cart(user_id=user.id, restaurant_id="R001")
    db_session.add(c1)
    db_session.flush()

    c2 = Cart(user_id=user.id, restaurant_id="R001")
    db_session.add(c2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_positive_cart_version_and_item_quantity(db_session):
    user = _new_user(db_session)
    bad_cart = Cart(user_id=user.id, restaurant_id="R001", version=0)
    db_session.add(bad_cart)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    user2 = _new_user(db_session)
    cart = Cart(user_id=user2.id, restaurant_id="R001", version=1)
    db_session.add(cart)
    db_session.flush()

    bad_item = CartItem(
        cart_id=cart.id,
        restaurant_id="R001",
        dish_id="D0001",
        quantity=0,
        customizations_json={},
        customization_hash=canonical_customization_hash({}),
    )
    db_session.add(bad_item)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_cart_dish_restaurant_mismatch_rejected_by_db(db_session):
    user = _new_user(db_session)
    cart = Cart(user_id=user.id, restaurant_id="R001")
    db_session.add(cart)
    db_session.flush()

    other_dish = db_session.scalars(
        select(Dish).where(Dish.restaurant_id != "R001").limit(1)
    ).first()
    assert other_dish is not None

    mismatch = CartItem(
        cart_id=cart.id,
        restaurant_id="R001",
        dish_id=other_dish.id,
        quantity=1,
        customizations_json={},
        customization_hash=canonical_customization_hash({}),
    )
    db_session.add(mismatch)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_customized_dish_lines_allowed_and_duplicates_prevented(db_session):
    user = _new_user(db_session)
    cart = Cart(user_id=user.id, restaurant_id="R001")
    db_session.add(cart)
    db_session.flush()

    c_mild = {"spice": "mild"}
    c_extra = {"spice": "extra"}
    item1 = CartItem(
        cart_id=cart.id,
        restaurant_id="R001",
        dish_id="D0001",
        quantity=1,
        customizations_json=c_mild,
        customization_hash=canonical_customization_hash(c_mild),
    )
    item2 = CartItem(
        cart_id=cart.id,
        restaurant_id="R001",
        dish_id="D0001",
        quantity=2,
        customizations_json=c_extra,
        customization_hash=canonical_customization_hash(c_extra),
    )
    db_session.add_all([item1, item2])
    db_session.flush()

    # Identical key ordering variation yields identical canonical hash -> rejected
    c_mild_dup = {"spice": "mild"}
    dup_item = CartItem(
        cart_id=cart.id,
        restaurant_id="R001",
        dish_id="D0001",
        quantity=1,
        customizations_json=c_mild_dup,
        customization_hash=canonical_customization_hash(c_mild_dup),
    )
    db_session.add(dup_item)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_invalid_order_status_and_fee_arithmetic_rejected(db_session):
    user = _new_user(db_session)
    cart = Cart(user_id=user.id, restaurant_id="R001")
    db_session.add(cart)
    db_session.flush()

    conf = CheckoutConfirmation(
        token_hash=_sha256_hex(secrets.token_urlsafe(32)),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=1,
        profile_hash=_sha256_hex("profile"),
        restaurant_id="R001",
        snapshot_total_inr=343,
        snapshot_json={"items": []},
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db_session.add(conf)
    db_session.flush()

    bad_status_order = Order(
        user_id=user.id,
        restaurant_id="R001",
        restaurant_name_snapshot="Chaat Hub 1",
        restaurant_city_snapshot="Bengaluru",
        confirmation_id=conf.id,
        status="COOKING",
        item_subtotal_inr=343,
        total_inr=343,
        diet_snapshot="veg",
        allergens_snapshot=[],
    )
    db_session.add(bad_status_order)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # Re-create confirmation in clean transaction to test fee arithmetic constraint
    user2 = _new_user(db_session)
    conf2 = CheckoutConfirmation(
        token_hash=_sha256_hex(secrets.token_urlsafe(32)),
        user_id=user2.id,
        cart_id=None,
        cart_version=1,
        profile_hash=_sha256_hex("profile"),
        restaurant_id="R001",
        snapshot_total_inr=343,
        snapshot_json={"items": []},
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db_session.add(conf2)
    db_session.flush()

    bad_math_order = Order(
        user_id=user2.id,
        restaurant_id="R001",
        restaurant_name_snapshot="Chaat Hub 1",
        restaurant_city_snapshot="Bengaluru",
        confirmation_id=conf2.id,
        status="PLACED",
        item_subtotal_inr=343,
        delivery_fee_inr=0,
        platform_fee_inr=0,
        tax_inr=0,
        discount_inr=0,
        total_inr=999,
        diet_snapshot="veg",
        allergens_snapshot=[],
    )
    db_session.add(bad_math_order)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_order_history_retained_when_user_deleted():
    uid = uuid.uuid4()
    order_id = uuid.uuid4()
    conf_id = uuid.uuid4()

    with SessionLocal() as db:
        user = User(id=uid, is_eval=True, city="Bengaluru", diet="veg")
        cart = Cart(user_id=uid, restaurant_id="R001")
        db.add(user)
        db.flush()

        db.add(cart)
        db.flush()

        conf = CheckoutConfirmation(
            id=conf_id,
            token_hash=_sha256_hex(secrets.token_urlsafe(32)),
            user_id=uid,
            cart_id=cart.id,
            cart_version=1,
            profile_hash=_sha256_hex("profile"),
            restaurant_id="R001",
            snapshot_total_inr=686,
            snapshot_json={"total": 686},
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            consumed_at=datetime.now(timezone.utc),
        )
        db.add(conf)
        db.flush()

        order = Order(
            id=order_id,
            user_id=uid,
            restaurant_id="R001",
            restaurant_name_snapshot="Chaat Hub 1",
            restaurant_city_snapshot="Bengaluru",
            confirmation_id=conf_id,
            status="PLACED",
            item_subtotal_inr=686,
            total_inr=686,
            diet_snapshot="veg",
            allergens_snapshot=["peanut"],
        )
        db.add(order)
        db.flush()

        db.add(
            OrderItem(
                order_id=order_id,
                dish_id="D0001",
                dish_name_snapshot="Mysore Masala Dosa",
                unit_price_inr=343,
                quantity=2,
                line_total_inr=686,
                customizations_snapshot={"extra": "ghee"},
                veg_type_snapshot="veg",
                jain_friendly_snapshot=False,
                allergens_snapshot=[],
            )
        )
        db.add(OrderEvent(order_id=order_id, from_status=None, to_status="PLACED"))
        db.commit()

    try:
        # Deleting the user must succeed without FK conflict and retain historical records
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id == uid))
            db.commit()

        with SessionLocal() as db:
            retained_order = db.get(Order, order_id)
            retained_conf = db.get(CheckoutConfirmation, conf_id)
            assert retained_order is not None
            assert retained_order.user_id is None
            assert retained_order.delivery_fee_inr == 0
            assert retained_order.platform_fee_inr == 0
            assert retained_order.tax_inr == 0
            assert retained_order.discount_inr == 0
            assert len(retained_order.items) == 1
            assert len(retained_order.events) == 1
            assert retained_conf is not None
            assert retained_conf.user_id is None
            assert retained_conf.cart_id is None
    finally:
        with SessionLocal() as db:
            db.execute(delete(Order).where(Order.id == order_id))
            db.execute(delete(CheckoutConfirmation).where(CheckoutConfirmation.id == conf_id))
            db.execute(delete(User).where(User.id == uid))
            db.commit()


def test_catalog_and_user_tables_intact(db_session):
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000
    tables = set(inspect(engine).get_table_names())
    assert {"restaurants", "dishes", "users", "user_allergens"}.issubset(tables)


def test_migration_downgrade_and_upgrade_roundtrip():
    cfg = Config(str(COMMERCE_API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(COMMERCE_API_DIR / "alembic"))

    try:
        command.downgrade(cfg, "0002_create_user_tables")
        tables_after_down = set(inspect(engine).get_table_names())
        assert "carts" not in tables_after_down
        assert "orders" not in tables_after_down
        assert {"restaurants", "dishes", "users", "user_allergens"}.issubset(tables_after_down)
    finally:
        command.upgrade(cfg, "head")

    tables_after_up = set(inspect(engine).get_table_names())
    assert {
        "carts",
        "cart_items",
        "checkout_confirmations",
        "orders",
        "order_items",
        "order_events",
    }.issubset(tables_after_up)

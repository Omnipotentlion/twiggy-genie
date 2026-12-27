"""S3.5 Checkout Preview, Order Placement, Tracking, Cancellation, and Concurrency tests."""

from __future__ import annotations

import concurrent.futures
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError, ErrorCode
from app.core.security import decode_access_token
from app.main import app
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CheckoutConfirmation, Order, OrderEvent
from app.models.user import User
from app.services.dietary import EMPTY_ALLERGEN_WARNING
from app.services.order import OrderService, hash_confirmation_token

client = TestClient(app)


@pytest.fixture()
def cleanup_registry():
    user_ids: list[uuid.UUID] = []
    order_ids: list[uuid.UUID] = []
    conf_ids: list[uuid.UUID] = []
    yield {"users": user_ids, "orders": order_ids, "confs": conf_ids}
    with SessionLocal() as db:
        if order_ids:
            db.execute(delete(Order).where(Order.id.in_(order_ids)))
        if user_ids:
            db.execute(delete(Order).where(Order.user_id.in_(user_ids)))
            db.execute(
                delete(CheckoutConfirmation).where(
                    CheckoutConfirmation.user_id.in_(user_ids)
                )
            )
        if conf_ids:
            db.execute(
                delete(CheckoutConfirmation).where(
                    CheckoutConfirmation.id.in_(conf_ids)
                )
            )
        if user_ids:
            db.execute(delete(User).where(User.id.in_(user_ids)))
        db.commit()


def _new_eval_user(
    cleanup_registry: dict[str, list[uuid.UUID]],
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 1000,
) -> tuple[uuid.UUID, dict[str, str]]:
    payload: dict[str, object] = {
        "diet": diet,
        "allergens": allergens or [],
        "city": city,
    }
    if budget is not None:
        payload["budget"] = budget
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200
    token = resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    cleanup_registry["users"].append(uid)
    return uid, {"Authorization": f"Bearer {token}"}


def _find_dish(
    *,
    veg_type: str = "veg",
    empty_allergens: bool = False,
    min_price: int = 0,
    jain_friendly: bool | None = None,
) -> tuple[Restaurant, Dish]:
    with SessionLocal() as db:
        stmt = (
            select(Dish, Restaurant)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.is_open.is_(True),
                Dish.veg_type == veg_type,
                Dish.price >= min_price,
            )
        )
        if empty_allergens:
            stmt = stmt.where(Dish.allergens == [])
        if jain_friendly is not None:
            stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
        row = db.execute(stmt.order_by(Restaurant.id, Dish.id).limit(1)).first()
        assert row is not None
        return row[1], row[0]


def _add_dish_to_cart(
    headers: dict[str, str],
    dish_id: str,
    *,
    quantity: int = 1,
    customizations: dict[str, object] | None = None,
) -> dict[str, object]:
    resp = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_id,
            "quantity": quantity,
            "customizations": customizations or {},
        },
    )
    assert resp.status_code == 200
    return resp.json()


# 1. Authentication required on all order endpoints
def test_order_endpoints_require_authentication():
    fake_id = uuid.uuid4()
    assert client.post("/api/orders/preview").status_code == 401
    assert client.post("/api/orders", json={"confirmation_token": "abc"}).status_code == 401
    assert client.get("/api/orders").status_code == 401
    assert client.get(f"/api/orders/{fake_id}").status_code == 401
    assert client.post(f"/api/orders/{fake_id}/cancel").status_code == 401


# 2. Successful preview stores only SHA-256 hash and never places an order
def test_preview_success_hashes_token_and_does_not_place_order(cleanup_registry):
    rest, dish = _find_dish(empty_allergens=True)
    uid, headers = _new_eval_user(cleanup_registry, budget=dish.price * 2)
    cart_body = _add_dish_to_cart(
        headers, dish.id, quantity=1, customizations={"spice": "mild"}
    )

    resp = client.post("/api/orders/preview", headers=headers)
    assert resp.status_code == 200
    preview = resp.json()

    assert preview["cart_id"] == cart_body["cart_id"]
    assert preview["cart_version"] == cart_body["version"]
    assert preview["restaurant_id"] == rest.id
    assert preview["item_subtotal_inr"] == dish.price
    assert preview["delivery_fee_inr"] == 0
    assert preview["platform_fee_inr"] == 0
    assert preview["tax_inr"] == 0
    assert preview["discount_inr"] == 0
    assert preview["total_inr"] == dish.price
    assert preview["eta_minutes"] >= dish.prep_minutes
    assert preview["eta_is_approximate"] is True
    assert EMPTY_ALLERGEN_WARNING in preview["warnings"]
    token = preview["confirmation_token"]
    assert isinstance(token, str) and len(token) >= 32

    digest = hash_confirmation_token(token)
    with SessionLocal() as db:
        # Must NOT have created any order yet
        assert db.scalar(select(func.count(Order.id)).where(Order.user_id == uid)) == 0
        # Stored token_hash matches SHA-256, plaintext never stored
        conf = db.scalar(
            select(CheckoutConfirmation).where(
                CheckoutConfirmation.token_hash == digest
            )
        )
        assert conf is not None
        assert conf.token_hash != token
        assert token not in str(conf.snapshot_json)
        assert conf.user_id == uid
        assert conf.cart_version == cart_body["version"]
        assert conf.snapshot_total_inr == dish.price
        assert conf.consumed_at is None
        cleanup_registry["confs"].append(conf.id)


# 3. Empty cart rejected
def test_preview_rejects_empty_cart(cleanup_registry):
    _, dish = _find_dish()
    _, headers = _new_eval_user(cleanup_registry)

    no_cart = client.post("/api/orders/preview", headers=headers)
    assert no_cart.status_code == 422
    assert no_cart.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR

    _add_dish_to_cart(headers, dish.id)
    assert client.delete("/api/cart", headers=headers).status_code == 200
    cleared = client.post("/api/orders/preview", headers=headers)
    assert cleared.status_code == 422
    assert cleared.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR


# 4. Closed restaurant, dietary, and allergen violations on preview and placement
def test_closed_restaurant_diet_and_allergen_violations_on_preview(cleanup_registry):
    _, non_jain_dish = _find_dish(jain_friendly=False)
    uid, headers = _new_eval_user(cleanup_registry, diet="veg")
    _add_dish_to_cart(headers, non_jain_dish.id)

    # Change diet to jain -> preview rejects with DIET_CONFLICT
    assert client.patch("/api/me", headers=headers, json={"diet": "jain"}).status_code == 200
    diet_prev = client.post("/api/orders/preview", headers=headers)
    assert diet_prev.status_code == 409
    assert diet_prev.json()["error"]["code"] == ErrorCode.DIET_CONFLICT

    # Switch back to veg and add allergen dish then declare allergen
    assert client.patch("/api/me", headers=headers, json={"diet": "veg"}).status_code == 200
    with SessionLocal() as db:
        peanut_dish = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.allergens.contains(["peanut"]),
            )
            .order_by(Dish.id)
        )
        assert peanut_dish is not None

    client.delete("/api/cart", headers=headers)
    _add_dish_to_cart(headers, peanut_dish.id)
    assert (
        client.patch("/api/me", headers=headers, json={"allergens": ["peanut"]}).status_code
        == 200
    )
    allergen_prev = client.post("/api/orders/preview", headers=headers)
    assert allergen_prev.status_code == 409
    assert allergen_prev.json()["error"]["code"] == ErrorCode.ALLERGEN_CONFLICT

    # Simulate restaurant closing between add and preview (restored in finally)
    assert client.patch("/api/me", headers=headers, json={"allergens": []}).status_code == 200
    rest_id = peanut_dish.restaurant_id
    with SessionLocal() as db:
        db.execute(
            update(Restaurant).where(Restaurant.id == rest_id).values(is_open=False)
        )
        db.commit()
    try:
        closed_prev = client.post("/api/orders/preview", headers=headers)
        assert closed_prev.status_code == 409
        assert closed_prev.json()["error"]["code"] == ErrorCode.RESTAURANT_CLOSED
    finally:
        with SessionLocal() as db:
            db.execute(
                update(Restaurant).where(Restaurant.id == rest_id).values(is_open=True)
            )
            db.commit()


# 5. Saved budget and configurable high-value approval rules
def test_budget_and_high_value_approvals(cleanup_registry, monkeypatch):
    _, dish = _find_dish(min_price=250)
    _, headers = _new_eval_user(cleanup_registry, budget=dish.price)
    _add_dish_to_cart(headers, dish.id, quantity=2)

    preview = client.post("/api/orders/preview", headers=headers).json()
    assert preview["budget_exceeded"] is True
    assert preview["requires_budget_approval"] is True
    assert preview["requires_high_value_approval"] is False
    token = preview["confirmation_token"]

    # Blocked without budget_approved=True
    denied = client.post("/api/orders", headers=headers, json={"confirmation_token": token})
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == ErrorCode.BUDGET_CONFIRMATION_REQUIRED

    # Succeeds once budget_approved=True
    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_token": token, "budget_approved": True},
    )
    assert placed.status_code == 201
    cleanup_registry["orders"].append(uuid.UUID(placed.json()["id"]))

    # Configurable high-value threshold (enabled in test only)
    monkeypatch.setenv("HIGH_VALUE_CONFIRMATION_ENABLED", "true")
    monkeypatch.setenv("HIGH_VALUE_THRESHOLD_INR", "200")
    get_settings.cache_clear()
    try:
        _, hv_headers = _new_eval_user(cleanup_registry, budget=None)
        _add_dish_to_cart(hv_headers, dish.id, quantity=1)
        hv_prev = client.post("/api/orders/preview", headers=hv_headers).json()
        assert hv_prev["requires_budget_approval"] is False
        assert hv_prev["requires_high_value_approval"] is True
        hv_token = hv_prev["confirmation_token"]

        hv_denied = client.post(
            "/api/orders", headers=hv_headers, json={"confirmation_token": hv_token}
        )
        assert hv_denied.status_code == 409
        assert hv_denied.json()["error"]["code"] == ErrorCode.HIGH_VALUE_APPROVAL_REQUIRED

        hv_ok = client.post(
            "/api/orders",
            headers=hv_headers,
            json={"confirmation_token": hv_token, "high_value_approved": True},
        )
        assert hv_ok.status_code == 201
        cleanup_registry["orders"].append(uuid.UUID(hv_ok.json()["id"]))
    finally:
        get_settings.cache_clear()


# 6. Invalid, missing, expired, wrong-user, and replayed tokens
def test_confirmation_token_security_checks(cleanup_registry):
    _, dish = _find_dish()
    _, headers_a = _new_eval_user(cleanup_registry, budget=5000)
    _, headers_b = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers_a, dish.id, quantity=1)

    # Missing / blank / invalid token
    assert (
        client.post("/api/orders", headers=headers_a, json={}).json()["error"]["code"]
        == ErrorCode.CONFIRMATION_REQUIRED
    )
    assert (
        client.post(
            "/api/orders", headers=headers_a, json={"confirmation_token": "   "}
        ).json()["error"]["code"]
        == ErrorCode.CONFIRMATION_REQUIRED
    )
    assert (
        client.post(
            "/api/orders", headers=headers_a, json={"confirmation_token": "unknown-tok"}
        ).json()["error"]["code"]
        == ErrorCode.CONFIRMATION_REQUIRED
    )

    # Preview for User A
    preview = client.post("/api/orders/preview", headers=headers_a).json()
    token = preview["confirmation_token"]

    # Wrong user rejected with 403 FORBIDDEN
    wrong_user = client.post(
        "/api/orders", headers=headers_b, json={"confirmation_token": token}
    )
    assert wrong_user.status_code == 403
    assert wrong_user.json()["error"]["code"] == ErrorCode.FORBIDDEN

    # Force expiry in DB -> 409 CONFIRMATION_EXPIRED
    digest = hash_confirmation_token(token)
    with SessionLocal() as db:
        db.execute(
            update(CheckoutConfirmation)
            .where(CheckoutConfirmation.token_hash == digest)
            .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=5))
        )
        db.commit()
    expired = client.post(
        "/api/orders", headers=headers_a, json={"confirmation_token": token}
    )
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == ErrorCode.CONFIRMATION_EXPIRED

    # Fresh preview -> place -> replay rejected with 409 CONFIRMATION_REPLAYED
    fresh_token = client.post("/api/orders/preview", headers=headers_a).json()[
        "confirmation_token"
    ]
    ok = client.post(
        "/api/orders", headers=headers_a, json={"confirmation_token": fresh_token}
    )
    assert ok.status_code == 201
    cleanup_registry["orders"].append(uuid.UUID(ok.json()["id"]))

    replay = client.post(
        "/api/orders", headers=headers_a, json={"confirmation_token": fresh_token}
    )
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == ErrorCode.CONFIRMATION_REPLAYED


# 7. Cart modification and profile modification after preview invalidate token
def test_cart_and_profile_modification_after_preview_invalidate_token(cleanup_registry):
    _, dish = _find_dish()
    _, headers = _new_eval_user(cleanup_registry, budget=5000)
    cart_body = _add_dish_to_cart(headers, dish.id, quantity=1)

    t1 = client.post("/api/orders/preview", headers=headers).json()["confirmation_token"]
    # Modify cart
    item_id = cart_body["items"][0]["id"]
    assert (
        client.patch(
            f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2}
        ).status_code
        == 200
    )
    stale_cart = client.post(
        "/api/orders", headers=headers, json={"confirmation_token": t1}
    )
    assert stale_cart.status_code == 409
    assert stale_cart.json()["error"]["code"] == ErrorCode.CART_CHANGED

    # Fresh preview then modify profile via PATCH /api/me
    t2 = client.post("/api/orders/preview", headers=headers).json()["confirmation_token"]
    assert (
        client.patch(
            "/api/me", headers=headers, json={"delivery_address": "New Address 42"}
        ).status_code
        == 200
    )
    stale_profile = client.post(
        "/api/orders", headers=headers, json={"confirmation_token": t2}
    )
    assert stale_profile.status_code == 409
    assert stale_profile.json()["error"]["code"] == ErrorCode.CART_CHANGED


# 8. Concurrent duplicate placement creates strictly ONE order
def test_concurrent_duplicate_order_placement(cleanup_registry):
    _, dish = _find_dish()
    uid, headers = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers, dish.id, quantity=1)
    token = client.post("/api/orders/preview", headers=headers).json()[
        "confirmation_token"
    ]

    def _submit():
        local_client = TestClient(app)
        return local_client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_token": token},
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit)
        f2 = pool.submit(_submit)
        responses = [f1.result(), f2.result()]

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201, 409]
    conflict_resp = next(r for r in responses if r.status_code == 409)
    assert conflict_resp.json()["error"]["code"] == ErrorCode.CONFIRMATION_REPLAYED

    with SessionLocal() as db:
        orders = db.scalars(select(Order).where(Order.user_id == uid)).all()
        assert len(orders) == 1
        cleanup_registry["orders"].append(orders[0].id)


# 9. Successful placement clears cart, bumps version, and preserves snapshots
def test_order_creation_clears_cart_and_preserves_history_snapshot(cleanup_registry):
    rest, dish = _find_dish()
    uid, headers = _new_eval_user(cleanup_registry, budget=5000)
    cart_before = _add_dish_to_cart(
        headers, dish.id, quantity=2, customizations={"extra": "ghee"}
    )
    preview = client.post("/api/orders/preview", headers=headers).json()

    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_token": preview["confirmation_token"]},
    )
    assert placed.status_code == 201
    order_data = placed.json()
    order_id = uuid.UUID(order_data["id"])
    cleanup_registry["orders"].append(order_id)

    assert order_data["status"] == "PLACED"
    assert order_data["total_inr"] == dish.price * 2
    assert len(order_data["items"]) == 1
    assert order_data["items"][0]["dish_name"] == dish.name
    assert order_data["items"][0]["customizations"] == {"extra": "ghee"}
    assert len(order_data["events"]) == 1
    assert order_data["events"][0]["to_status"] == "PLACED"
    # No fabricated rider tracking info
    assert "rider" not in order_data

    # Cart cleared and version incremented
    cart_after = client.get("/api/cart", headers=headers).json()
    assert cart_after["items"] == []
    assert cart_after["restaurant"] is None
    assert cart_after["version"] == cart_before["version"] + 1

    # Simulate catalog rename & price change, verify historical snapshot preserved
    orig_name, orig_price = dish.name, dish.price
    with SessionLocal() as db:
        db.execute(
            update(Dish)
            .where(Dish.id == dish.id)
            .values(name="MODIFIED NAME", price=9999)
        )
        db.commit()
    try:
        tracked = client.get(f"/api/orders/{order_id}", headers=headers)
        assert tracked.status_code == 200
        assert tracked.json()["items"][0]["dish_name"] == orig_name
        assert tracked.json()["items"][0]["unit_price_inr"] == orig_price
        assert tracked.json()["restaurant_name"] == rest.name
        assert any(o["id"] == str(order_id) for o in client.get("/api/orders", headers=headers).json())
    finally:
        with SessionLocal() as db:
            db.execute(
                update(Dish)
                .where(Dish.id == dish.id)
                .values(name=orig_name, price=orig_price)
            )
            db.commit()


# 10. Transaction rollback keeps confirmation unconsumed and cart intact
def test_place_order_rollback_restores_confirmation_and_cart(cleanup_registry):
    _, dish = _find_dish()
    uid, headers = _new_eval_user(cleanup_registry, budget=100)  # triggers budget check AFTER consume
    _add_dish_to_cart(headers, dish.id, quantity=1)
    preview = client.post("/api/orders/preview", headers=headers).json()
    token = preview["confirmation_token"]

    denied = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_token": token, "budget_approved": False},
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == ErrorCode.BUDGET_CONFIRMATION_REQUIRED

    digest = hash_confirmation_token(token)
    with SessionLocal() as db:
        conf = db.scalar(
            select(CheckoutConfirmation).where(
                CheckoutConfirmation.token_hash == digest
            )
        )
        assert conf is not None
        assert conf.consumed_at is None
        assert db.scalar(select(func.count(Order.id)).where(Order.user_id == uid)) == 0
        cart = db.scalar(select(Cart).where(Cart.user_id == uid))
        assert cart is not None and cart.restaurant_id == dish.restaurant_id


# 11. Cancellation eligibility & ownership isolation
def test_order_cancellation_eligibility_and_ownership(cleanup_registry):
    _, dish = _find_dish()
    _, headers_a = _new_eval_user(cleanup_registry, budget=5000)
    _, headers_b = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers_a, dish.id, quantity=1)
    tok = client.post("/api/orders/preview", headers=headers_a).json()[
        "confirmation_token"
    ]
    order_id = uuid.UUID(
        client.post("/api/orders", headers=headers_a, json={"confirmation_token": tok}).json()["id"]
    )
    cleanup_registry["orders"].append(order_id)

    # Wrong user cannot view or cancel
    assert client.get(f"/api/orders/{order_id}", headers=headers_b).status_code == 403
    assert client.post(f"/api/orders/{order_id}/cancel", headers=headers_b).status_code == 403

    # Cannot cancel once PREPARING
    with SessionLocal() as db:
        db.execute(
            update(Order).where(Order.id == order_id).values(status="PREPARING")
        )
        db.commit()
    prep_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=headers_a)
    assert prep_cancel.status_code == 409
    assert prep_cancel.json()["error"]["code"] == ErrorCode.INVALID_ORDER_STATE

    # Can cancel in ACCEPTED
    with SessionLocal() as db:
        db.execute(
            update(Order).where(Order.id == order_id).values(status="ACCEPTED")
        )
        db.commit()
    ok_cancel = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers_a,
        json={"reason": "Changed my mind"},
    )
    assert ok_cancel.status_code == 200
    body = ok_cancel.json()
    assert body["status"] == "CANCELLED"
    assert body["events"][-1]["from_status"] == "ACCEPTED"
    assert body["events"][-1]["to_status"] == "CANCELLED"
    assert body["events"][-1]["note"] == "Changed my mind"

    # Cannot cancel an already cancelled order
    again = client.post(f"/api/orders/{order_id}/cancel", headers=headers_a)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == ErrorCode.INVALID_ORDER_STATE


# 12. Targeted snapshot validation regression tests
def test_place_order_rejects_offsetting_dish_price_changes(cleanup_registry):
    with SessionLocal() as db:
        dishes = db.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
            .order_by(Restaurant.id, Dish.id)
            .limit(2)
        ).all()
        assert len(dishes) == 2
        d1, d2 = dishes[0], dishes[1]
        assert d1.restaurant_id == d2.restaurant_id

    uid, headers = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers, d1.id, quantity=1)
    _add_dish_to_cart(headers, d2.id, quantity=1)
    preview = client.post("/api/orders/preview", headers=headers).json()
    token = preview["confirmation_token"]

    orig_p1, orig_p2 = d1.price, d2.price
    with SessionLocal() as db:
        db.execute(update(Dish).where(Dish.id == d1.id).values(price=orig_p1 + 10))
        db.execute(update(Dish).where(Dish.id == d2.id).values(price=orig_p2 - 10))
        db.commit()
    try:
        resp = client.post(
            "/api/orders", headers=headers, json={"confirmation_token": token}
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == ErrorCode.CART_CHANGED

        # Failed placement must not consume token or clear cart
        digest = hash_confirmation_token(token)
        with SessionLocal() as db:
            conf = db.scalar(
                select(CheckoutConfirmation).where(
                    CheckoutConfirmation.token_hash == digest
                )
            )
            assert conf is not None and conf.consumed_at is None
            cart = db.scalar(select(Cart).where(Cart.user_id == uid))
            assert cart is not None and cart.restaurant_id == d1.restaurant_id
    finally:
        with SessionLocal() as db:
            db.execute(update(Dish).where(Dish.id == d1.id).values(price=orig_p1))
            db.execute(update(Dish).where(Dish.id == d2.id).values(price=orig_p2))
            db.commit()


def test_place_order_rejects_dish_name_change_after_preview(cleanup_registry):
    _, dish = _find_dish()
    uid, headers = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers, dish.id, quantity=1)
    token = client.post("/api/orders/preview", headers=headers).json()[
        "confirmation_token"
    ]

    orig_name = dish.name
    with SessionLocal() as db:
        db.execute(
            update(Dish).where(Dish.id == dish.id).values(name=f"{orig_name} Renamed")
        )
        db.commit()
    try:
        resp = client.post(
            "/api/orders", headers=headers, json={"confirmation_token": token}
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == ErrorCode.CART_CHANGED

        digest = hash_confirmation_token(token)
        with SessionLocal() as db:
            conf = db.scalar(
                select(CheckoutConfirmation).where(
                    CheckoutConfirmation.token_hash == digest
                )
            )
            assert conf is not None and conf.consumed_at is None
    finally:
        with SessionLocal() as db:
            db.execute(update(Dish).where(Dish.id == dish.id).values(name=orig_name))
            db.commit()


def test_place_order_rejects_allergen_metadata_change_after_preview(cleanup_registry):
    _, dish = _find_dish(empty_allergens=True)
    uid, headers = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(headers, dish.id, quantity=1)
    token = client.post("/api/orders/preview", headers=headers).json()[
        "confirmation_token"
    ]

    orig_allergens = list(dish.allergens)
    with SessionLocal() as db:
        db.execute(
            update(Dish).where(Dish.id == dish.id).values(allergens=["dairy"])
        )
        db.commit()
    try:
        resp = client.post(
            "/api/orders", headers=headers, json={"confirmation_token": token}
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == ErrorCode.CART_CHANGED

        digest = hash_confirmation_token(token)
        with SessionLocal() as db:
            conf = db.scalar(
                select(CheckoutConfirmation).where(
                    CheckoutConfirmation.token_hash == digest
                )
            )
            assert conf is not None and conf.consumed_at is None
            assert db.scalar(select(func.count(Order.id)).where(Order.user_id == uid)) == 0
    finally:
        with SessionLocal() as db:
            db.execute(
                update(Dish).where(Dish.id == dish.id).values(allergens=orig_allergens)
            )
            db.commit()


def test_operator_lifecycle_transitions_and_auth_enforcement(cleanup_registry):
    _, dish = _find_dish()
    _, customer_headers = _new_eval_user(cleanup_registry, budget=5000)
    _, other_headers = _new_eval_user(cleanup_registry, budget=5000)
    _add_dish_to_cart(customer_headers, dish.id, quantity=1)
    tok = client.post("/api/orders/preview", headers=customer_headers).json()[
        "confirmation_token"
    ]
    placed = client.post(
        "/api/orders",
        headers=customer_headers,
        json={"confirmation_token": tok},
    )
    assert placed.status_code == 201
    order_id = placed.json()["id"]
    cleanup_registry["orders"].append(uuid.UUID(order_id))

    op_key = get_settings().operator_api_key
    op_headers = {"X-Operator-Key": op_key}

    # Customer JWT or missing/wrong operator key cannot update order status
    assert (
        client.post(
            f"/api/operator/orders/{order_id}/status",
            headers=customer_headers,
            json={"status": "ORDER_ACCEPTED"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/api/operator/orders/{order_id}/status",
            headers={"X-Operator-Key": "wrong-key"},
            json={"status": "ORDER_ACCEPTED"},
        ).status_code
        == 403
    )

    # Reject invalid jump straight from PLACED -> DELIVERED
    bad_jump = client.post(
        f"/api/operator/orders/{order_id}/status",
        headers=op_headers,
        json={"status": "DELIVERED"},
    )
    assert bad_jump.status_code == 409
    assert bad_jump.json()["error"]["code"] == ErrorCode.INVALID_ORDER_STATE

    # Valid end-to-end progression
    stages = [
        ("ORDER_ACCEPTED", "Kitchen accepted the order."),
        ("PREPARING", "Chef started preparing items."),
        ("PACKED", "Sealed with tamper-evident label."),
        ("READY_FOR_PICKUP", "Waiting at dispatch counter."),
        ("OUT_FOR_DELIVERY", "Handed over to delivery executive."),
        ("DELIVERED", "Delivered to customer door."),
    ]
    for target_status, note in stages:
        resp = client.post(
            f"/api/operator/orders/{order_id}/status",
            headers=op_headers,
            json={"status": target_status, "note": note},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == target_status
        assert body["events"][-1]["to_status"] == target_status
        assert body["events"][-1]["note"] == note
        assert body["events"][-1]["created_at"]

    # Terminal DELIVERED rejects further transitions and customer cancel
    assert (
        client.post(
            f"/api/operator/orders/{order_id}/status",
            headers=op_headers,
            json={"status": "DELIVERY_FAILED"},
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/orders/{order_id}/cancel", headers=customer_headers).status_code
        == 409
    )
    # Cross-user order tracking still forbidden
    assert client.get(f"/api/orders/{order_id}", headers=other_headers).status_code == 403

    # Also verify DELIVERY_FAILED terminal branch on a second order
    _add_dish_to_cart(customer_headers, dish.id, quantity=1)
    tok2 = client.post("/api/orders/preview", headers=customer_headers).json()[
        "confirmation_token"
    ]
    oid2 = client.post(
        "/api/orders", headers=customer_headers, json={"confirmation_token": tok2}
    ).json()["id"]
    cleanup_registry["orders"].append(uuid.UUID(oid2))
    for st in ("ORDER_ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERY_FAILED"):
        r = client.post(
            f"/api/operator/orders/{oid2}/status",
            headers=op_headers,
            json={"status": st},
        )
        assert r.status_code == 200
    assert (
        client.post(
            f"/api/operator/orders/{oid2}/status",
            headers=op_headers,
            json={"status": "DELIVERED"},
        ).status_code
        == 409
    )

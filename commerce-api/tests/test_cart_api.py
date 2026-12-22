"""S3.4 Cart REST API integration tests."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.db import SessionLocal
from app.core.errors import ErrorCode
from app.core.security import decode_access_token
from app.main import app
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart
from app.models.user import User
from app.repositories.user import UserRepository
from app.services.dietary import EMPTY_ALLERGEN_WARNING

client = TestClient(app)


@pytest.fixture()
def created_user_ids():
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


def _create_eval_headers(
    created_user_ids: list[uuid.UUID],
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 500,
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
    created_user_ids.append(uid)
    return uid, {"Authorization": f"Bearer {token}"}


def _find_open_veg_dish(*, empty_allergens: bool = False, exclude_restaurant: str | None = None) -> tuple[Restaurant, Dish]:
    with SessionLocal() as db:
        stmt = (
            select(Dish, Restaurant)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
        )
        if empty_allergens:
            stmt = stmt.where(Dish.allergens == [])
        if exclude_restaurant is not None:
            stmt = stmt.where(Restaurant.id != exclude_restaurant)
        row = db.execute(stmt.order_by(Restaurant.id, Dish.id).limit(1)).first()
        assert row is not None
        return row[1], row[0]


# 1. Authentication required on all 5 cart endpoints
def test_cart_endpoints_require_authentication():
    fake_id = uuid.uuid4()
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/cart/items", json={"dish_id": "D0001"}).status_code == 401
    assert client.patch(f"/api/cart/items/{fake_id}", json={"quantity": 2}).status_code == 401
    assert client.delete(f"/api/cart/items/{fake_id}").status_code == 401
    assert client.delete("/api/cart").status_code == 401


# 2. GET /api/cart is read-only and does not create a cart row
def test_get_cart_empty_does_not_persist_row(created_user_ids):
    uid, headers = _create_eval_headers(created_user_ids)
    resp = client.get("/api/cart", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["cart_id"] is None
    assert body["restaurant"] is None
    assert body["items"] == []
    assert body["item_count"] == 0
    assert body["item_subtotal_inr"] == 0
    assert body["version"] == 0
    assert body["saved_budget_inr"] == 500
    assert body["budget_exceeded"] is False

    with SessionLocal() as db:
        assert db.scalar(select(Cart).where(Cart.user_id == uid)) is None


# 3. Full CRUD lifecycle, version increments, budget indicator, and empty-allergen warning
def test_cart_crud_lifecycle_budget_and_empty_allergen_warning(created_user_ids):
    _, dish = _find_open_veg_dish(empty_allergens=True)
    _, headers = _create_eval_headers(created_user_ids, budget=dish.price)

    added = client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish.id, "quantity": 1, "customizations": {"spice": "mild"}},
    )
    assert added.status_code == 200
    body = added.json()
    assert body["version"] == 2
    assert body["item_count"] == 1
    assert body["item_subtotal_inr"] == dish.price
    assert body["budget_exceeded"] is False
    assert EMPTY_ALLERGEN_WARNING in body["warnings"]
    assert body["items"][0]["allergen_metadata_note"] == EMPTY_ALLERGEN_WARNING
    item_id = body["items"][0]["id"]

    # Increase quantity past saved budget
    patched = client.patch(
        f"/api/cart/items/{item_id}",
        headers=headers,
        json={"quantity": 2},
    )
    assert patched.status_code == 200
    p_body = patched.json()
    assert p_body["version"] == 3
    assert p_body["item_count"] == 2
    assert p_body["item_subtotal_inr"] == dish.price * 2
    assert p_body["budget_exceeded"] is True

    # Delete last item clears restaurant binding and increments version
    deleted = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert deleted.status_code == 200
    d_body = deleted.json()
    assert d_body["version"] == 4
    assert d_body["items"] == []
    assert d_body["restaurant"] is None

    # Re-add and clear entire cart via DELETE /api/cart
    readded = client.post("/api/cart/items", headers=headers, json={"dish_id": dish.id})
    assert readded.status_code == 200
    cleared = client.delete("/api/cart", headers=headers)
    assert cleared.status_code == 200
    c_body = cleared.json()
    assert c_body["items"] == []
    assert c_body["restaurant"] is None
    assert c_body["version"] == 6


# 4. Single-restaurant restriction and explicit replace_cart=True
def test_single_restaurant_guard_and_replace_cart_api(created_user_ids):
    rest_a, dish_a = _find_open_veg_dish()
    rest_b, dish_b = _find_open_veg_dish(exclude_restaurant=rest_a.id)
    _, headers = _create_eval_headers(created_user_ids)

    r1 = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_a.id})
    assert r1.status_code == 200
    cart_version = r1.json()["version"]

    conflict = client.post("/api/cart/items", headers=headers, json={"dish_id": dish_b.id})
    assert conflict.status_code == 409
    err = conflict.json()["error"]
    assert err["code"] == ErrorCode.CART_RESTAURANT_CONFLICT
    assert rest_a.name in err["message"]
    assert err["details"]["cart_version"] == cart_version
    assert err["details"]["cart_restaurant_id"] == rest_a.id
    assert err["details"]["requested_restaurant_id"] == rest_b.id

    # Missing expected_cart_version -> 409 CART_CHANGED
    missing_ver = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_b.id,
            "quantity": 2,
            "replace_cart": True,
            "expected_restaurant_id": rest_a.id,
        },
    )
    assert missing_ver.status_code == 409
    assert missing_ver.json()["error"]["code"] == ErrorCode.CART_CHANGED

    # Stale expected_cart_version -> 409 CART_CHANGED
    stale_ver = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_b.id,
            "quantity": 2,
            "replace_cart": True,
            "expected_cart_version": cart_version + 99,
            "expected_restaurant_id": rest_a.id,
        },
    )
    assert stale_ver.status_code == 409
    assert stale_ver.json()["error"]["code"] == ErrorCode.CART_CHANGED

    # Mismatched expected_restaurant_id -> 409 CART_CHANGED
    wrong_rest = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_b.id,
            "quantity": 2,
            "replace_cart": True,
            "expected_cart_version": cart_version,
            "expected_restaurant_id": rest_b.id,
        },
    )
    assert wrong_rest.status_code == 409
    assert wrong_rest.json()["error"]["code"] == ErrorCode.CART_CHANGED

    # Valid replacement with matching optimistic concurrency fields succeeds
    replaced = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_b.id,
            "quantity": 2,
            "replace_cart": True,
            "expected_cart_version": cart_version,
            "expected_restaurant_id": rest_a.id,
        },
    )
    assert replaced.status_code == 200
    r_body = replaced.json()
    assert r_body["restaurant"]["id"] == rest_b.id
    assert r_body["version"] == cart_version + 1
    assert len(r_body["items"]) == 1
    assert r_body["items"][0]["dish_id"] == dish_b.id
    assert r_body["items"][0]["quantity"] == 2


# 5. Profile-change invalidation wired into PATCH /api/me
def test_patch_me_invalidates_cart_version_and_surfaces_diet_warning(created_user_ids):
    with SessionLocal() as db:
        non_jain_veg = db.scalar(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.jain_friendly.is_(False),
            )
            .order_by(Dish.id)
        )
        assert non_jain_veg is not None

    _, headers = _create_eval_headers(created_user_ids, diet="veg")
    added = client.post("/api/cart/items", headers=headers, json={"dish_id": non_jain_veg.id})
    assert added.status_code == 200
    prev_version = added.json()["version"]

    patched_me = client.patch("/api/me", headers=headers, json={"diet": "jain"})
    assert patched_me.status_code == 200

    cart_after = client.get("/api/cart", headers=headers)
    assert cart_after.status_code == 200
    assert cart_after.json()["version"] == prev_version + 1
    assert any("jain" in w.lower() for w in cart_after.json()["warnings"])


# 6. Ownership isolation across users
def test_cart_ownership_isolation(created_user_ids):
    _, dish = _find_open_veg_dish()
    _, headers_a = _create_eval_headers(created_user_ids)
    _, headers_b = _create_eval_headers(created_user_ids)

    added = client.post("/api/cart/items", headers=headers_a, json={"dish_id": dish.id})
    assert added.status_code == 200
    item_a_id = added.json()["items"][0]["id"]

    # User B sees empty cart and cannot modify/delete User A's item
    assert client.get("/api/cart", headers=headers_b).json()["items"] == []
    assert (
        client.patch(
            f"/api/cart/items/{item_a_id}",
            headers=headers_b,
            json={"quantity": 5},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/cart/items/{item_a_id}", headers=headers_b).status_code
        == 404
    )


# 7. Request validation (boolean quantity, zero quantity, invalid UUID)
def test_cart_request_validation(created_user_ids):
    _, dish = _find_open_veg_dish()
    _, headers = _create_eval_headers(created_user_ids)

    assert (
        client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": dish.id, "quantity": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": dish.id, "quantity": 0},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/cart/items/not-a-uuid",
            headers=headers,
            json={"quantity": 2},
        ).status_code
        == 422
    )
    # Unexpected request fields (e.g. spoofed user_id) rejected via extra="forbid"
    assert (
        client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": dish.id, "quantity": 1, "user_id": str(uuid.uuid4())},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/cart/items/{uuid.uuid4()}",
            headers=headers,
            json={"quantity": 2, "user_id": str(uuid.uuid4())},
        ).status_code
        == 422
    )


def test_profile_update_rolls_back_if_on_profile_changed_raises(created_user_ids):
    uid, _ = _create_eval_headers(created_user_ids, diet="veg", allergens=["peanut"])

    def _boom(_db, _uid):
        raise RuntimeError("simulated cart invalidation failure")

    with SessionLocal() as db:
        user = UserRepository.get_by_id(db, uid)
        assert user is not None
        with pytest.raises(RuntimeError, match="simulated cart invalidation failure"):
            UserRepository.update_profile(
                db,
                user,
                updates={"diet": "nonveg"},
                allergens=["dairy"],
                on_profile_changed=_boom,
            )

    # Profile and allergens must remain unchanged after rollback
    with SessionLocal() as db:
        persisted = UserRepository.get_by_id(db, uid)
        assert persisted is not None
        assert persisted.diet == "veg"
        assert {ua.allergen for ua in persisted.allergens} == {"peanut"}

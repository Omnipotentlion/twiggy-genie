"""S3.2 tests: error envelope, profile API (/api/me), and deterministic guardrails."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError, ErrorCode
from app.core.security import decode_access_token
from app.main import app
from app.models.user import User
from app.schemas.profile import ProfileUpdateRequest
from app.services.dietary import EMPTY_ALLERGEN_WARNING, validate_dish_for_user
from app.services.eta import estimate_delivery_eta
from app.services.pricing import (
    calculate_fee_breakdown,
    ensure_approvals_satisfied,
    evaluate_order_approvals,
)
from app.services.profile import ProfileService

client = TestClient(app)


@pytest.fixture()
def created_user_ids():
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


# 1. Standardized error envelope
def test_standard_error_envelope_for_auth_not_found_and_validation():
    unauth = client.get("/api/me")
    assert unauth.status_code == 401
    assert set(unauth.json().keys()) == {"error"}
    assert unauth.json()["error"]["code"] == ErrorCode.AUTH_REQUIRED
    assert isinstance(unauth.json()["error"]["details"], dict)

    not_found = client.get("/api/restaurants/R999")
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == ErrorCode.NOT_FOUND

    invalid = client.get("/api/restaurants", params={"page": 0})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR
    assert "errors" in invalid.json()["error"]["details"]


# 2 & 3. GET /api/me and PATCH /api/me (registered + eval users)
def test_get_and_patch_me_registered_user(created_user_ids):
    email = f"profile-{uuid.uuid4().hex[:10]}@example.com"
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "Password123!",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": 500,
        },
    )
    assert signup.status_code == 201
    uid = uuid.UUID(signup.json()["user"]["id"])
    created_user_ids.append(uid)
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    me = client.get("/api/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["allergens"] == ["peanut"]

    updated = client.patch(
        "/api/me",
        headers=headers,
        json={
            "city": "  New   Delhi ",
            "delivery_address": "Connaught Place",
            "lat": 28.6315,
            "lng": 77.2167,
            "diet": "jain",
            "allergens": ["dairy", "tree_nut", "dairy"],
            "default_budget": 900,
        },
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["city"] == "New Delhi"
    assert body["delivery_address"] == "Connaught Place"
    assert body["lat"] == 28.6315
    assert body["lng"] == 77.2167
    assert body["diet"] == "jain"
    assert body["allergens"] == ["dairy", "tree_nut"]
    assert body["default_budget"] == 900

    # Clear nullable fields explicitly
    cleared = client.patch(
        "/api/me",
        headers=headers,
        json={"default_budget": None, "lat": None, "lng": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["default_budget"] is None
    assert cleared.json()["lat"] is None
    assert cleared.json()["lng"] is None


def test_get_and_patch_me_works_for_eval_user_and_triggers_hook(created_user_ids):
    tok_resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["soy"], "city": "Mumbai", "budget": 450},
    )
    assert tok_resp.status_code == 200
    token = tok_resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    created_user_ids.append(uid)
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["is_eval"] is True
    assert me.json()["allergens"] == ["soy"]

    # Verify ProfileService.update_profile invokes the S3.4 invalidation hook
    hook_calls: list[uuid.UUID] = []
    with SessionLocal() as db:
        user = db.get(User, uid)
        assert user is not None
        ProfileService.update_profile(
            db,
            user,
            ProfileUpdateRequest(diet="nonveg"),
            on_profile_changed=lambda _db, changed_uid: hook_calls.append(changed_uid),
        )
    assert hook_calls == [uid]


@pytest.mark.parametrize(
    "payload",
    [
        {"diet": "vegan"},
        {"diet": None},
        {"allergens": ["sesame"]},
        {"allergens": None},
        {"city": ""},
        {"city": "   "},
        {"city": None},
        {"default_budget": -10},
        {"default_budget": True},
        {"lat": 12.97},  # missing lng when user has none
        {"lat": 95.0, "lng": 77.5},
    ],
)
def test_patch_me_validation_rejects_invalid_updates(created_user_ids, payload):
    tok_resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru"},
    )
    token = tok_resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    created_user_ids.append(uid)

    resp = client.patch(
        "/api/me",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR


# 4. Deterministic dietary & allergen validation
def test_dietary_and_allergen_guardrails():
    # Closed restaurant rejected
    with pytest.raises(AppError) as closed_err:
        validate_dish_for_user(
            dish_id="D0001",
            dish_name="Dosa",
            dish_veg_type="veg",
            dish_jain_friendly=True,
            dish_allergens=[],
            user_diet="veg",
            user_allergens=[],
            restaurant_id="R001",
            restaurant_is_open=False,
        )
    assert closed_err.value.code == ErrorCode.RESTAURANT_CLOSED

    # Diet conflicts
    with pytest.raises(AppError) as veg_err:
        validate_dish_for_user(
            dish_id="D0002",
            dish_name="Omelette",
            dish_veg_type="egg",
            dish_jain_friendly=False,
            dish_allergens=["egg"],
            user_diet="veg",
            user_allergens=[],
        )
    assert veg_err.value.code == ErrorCode.DIET_CONFLICT

    with pytest.raises(AppError) as jain_err:
        validate_dish_for_user(
            dish_id="D0003",
            dish_name="Aloo Paratha",
            dish_veg_type="veg",
            dish_jain_friendly=False,
            dish_allergens=["gluten"],
            user_diet="jain",
            user_allergens=[],
        )
    assert jain_err.value.code == ErrorCode.DIET_CONFLICT

    with pytest.raises(AppError) as egg_err:
        validate_dish_for_user(
            dish_id="D0004",
            dish_name="Chicken Biryani",
            dish_veg_type="nonveg",
            dish_jain_friendly=False,
            dish_allergens=[],
            user_diet="eggetarian",
            user_allergens=[],
        )
    assert egg_err.value.code == ErrorCode.DIET_CONFLICT

    # Allergen conflict
    with pytest.raises(AppError) as allergen_err:
        validate_dish_for_user(
            dish_id="D0005",
            dish_name="Peanut Chutney",
            dish_veg_type="veg",
            dish_jain_friendly=True,
            dish_allergens=["peanut"],
            user_diet="veg",
            user_allergens=["peanut", "soy"],
        )
    assert allergen_err.value.code == ErrorCode.ALLERGEN_CONFLICT
    assert allergen_err.value.details["conflicting_allergens"] == ["peanut"]

    # Empty allergen metadata emits uncertainty warning (never claims allergen-free)
    ok = validate_dish_for_user(
        dish_id="D0001",
        dish_name="Mysore Masala Dosa",
        dish_veg_type="veg",
        dish_jain_friendly=False,
        dish_allergens=[],
        user_diet="veg",
        user_allergens=["peanut"],
    )
    assert EMPTY_ALLERGEN_WARNING in ok.warnings


# 5. ETA estimation
def test_eta_exact_vs_approximate_fallback():
    exact = estimate_delivery_eta(
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        prep_minutes=15,
        user_lat=12.9716,
        user_lng=77.5946,
        user_city="Bengaluru",
    )
    assert exact.eta_is_approximate is False
    assert exact.eta_minutes == exact.prep_minutes + exact.travel_minutes
    assert exact.travel_minutes >= 5

    approx = estimate_delivery_eta(
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        prep_minutes=15,
        user_lat=None,
        user_lng=None,
        user_city="Bengaluru",
    )
    assert approx.eta_is_approximate is True
    assert "fallback" in approx.note.lower()

    with pytest.raises(AppError) as bad_city:
        estimate_delivery_eta(
            restaurant_lat=13.04221,
            restaurant_lng=77.61355,
            prep_minutes=15,
            user_lat=None,
            user_lng=None,
            user_city="Atlantis",
        )
    assert bad_city.value.code == ErrorCode.VALIDATION_ERROR


# 6 & 7. Zero-default fees and separate budget vs high-value approval policies
def test_pricing_zero_defaults_and_approval_policies(monkeypatch):
    breakdown = calculate_fee_breakdown(650)
    assert breakdown.item_subtotal_inr == 650
    assert breakdown.delivery_fee_inr == 0
    assert breakdown.platform_fee_inr == 0
    assert breakdown.tax_inr == 0
    assert breakdown.discount_inr == 0
    assert breakdown.total_inr == 650

    # Default: high-value threshold disabled, saved budget enforced separately
    eval_default = evaluate_order_approvals(total_inr=2500, saved_budget_inr=1000)
    assert eval_default.high_value_enabled is False
    assert eval_default.requires_high_value_approval is False
    assert eval_default.requires_budget_approval is True

    with pytest.raises(AppError) as budget_err:
        ensure_approvals_satisfied(eval_default, budget_approved=False, high_value_approved=False)
    assert budget_err.value.code == ErrorCode.BUDGET_CONFIRMATION_REQUIRED

    # Once saved budget is approved, high-value check does not block when disabled
    ensure_approvals_satisfied(eval_default, budget_approved=True, high_value_approved=False)

    # When configurable high-value flag is enabled, it enforces independently
    monkeypatch.setenv("HIGH_VALUE_CONFIRMATION_ENABLED", "true")
    monkeypatch.setenv("HIGH_VALUE_THRESHOLD_INR", "2000")
    get_settings.cache_clear()
    try:
        eval_hv = evaluate_order_approvals(total_inr=2500, saved_budget_inr=None)
        assert eval_hv.requires_budget_approval is False
        assert eval_hv.requires_high_value_approval is True

        with pytest.raises(AppError) as hv_err:
            ensure_approvals_satisfied(eval_hv, budget_approved=False, high_value_approved=False)
        assert hv_err.value.code == ErrorCode.HIGH_VALUE_APPROVAL_REQUIRED

        ensure_approvals_satisfied(eval_hv, budget_approved=False, high_value_approved=True)
    finally:
        get_settings.cache_clear()

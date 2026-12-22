"""S2.3 POST /api/eval/token integration tests."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.api.deps import get_current_user
from app.core.db import SessionLocal
from app.core.security import decode_access_token
from app.main import app
from app.models.user import User
from app.repositories.user import UserRepository

client = TestClient(app)


@pytest.fixture()
def created_user_ids():
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


def _probe_client() -> TestClient:
    probe_app = FastAPI()

    @probe_app.get("/_test/me")
    def me(current_user: User = Depends(get_current_user)):
        return {
            "id": str(current_user.id),
            "is_eval": current_user.is_eval,
            "diet": current_user.diet,
            "city": current_user.city,
            "default_budget": current_user.default_budget,
            "allergens": sorted(ua.allergen for ua in current_user.allergens),
        }

    return TestClient(probe_app)


# 1, 2, 3, 4 & 5. Valid request, exact {"token": ...} body, get_current_user resolution, persisted fields
def test_eval_token_valid_request_and_exact_contract(created_user_ids):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanut", "dairy"],
            "city": "  Bengaluru  ",
            "budget": 500,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert list(body.keys()) == ["token"]
    token = body["token"]
    assert isinstance(token, str) and len(token) > 20

    claims = decode_access_token(token)
    uid = uuid.UUID(claims["sub"])
    created_user_ids.append(uid)
    assert claims["is_eval"] is True

    # Verify persistence directly
    with SessionLocal() as db:
        db_user = UserRepository.get_by_id(db, uid)
        assert db_user is not None
        assert db_user.is_eval is True
        assert db_user.email is None
        assert db_user.password_hash is None
        assert db_user.diet == "veg"
        assert db_user.city == "Bengaluru"
        assert db_user.default_budget == 500
        assert {ua.allergen for ua in db_user.allergens} == {"peanut", "dairy"}

    # Verify authentication via shared get_current_user dependency
    probe = _probe_client()
    me = probe.get("/_test/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    me_body = me.json()
    assert me_body == {
        "id": str(uid),
        "is_eval": True,
        "diet": "veg",
        "city": "Bengaluru",
        "default_budget": 500,
        "allergens": ["dairy", "peanut"],
    }


# 6. Identical requests create distinct fresh users and distinct tokens
def test_eval_token_identical_requests_create_distinct_users(created_user_ids):
    payload = {
        "diet": "jain",
        "allergens": ["tree_nut"],
        "city": "Mumbai",
        "budget": 750,
    }
    r1 = client.post("/api/eval/token", json=payload)
    r2 = client.post("/api/eval/token", json=payload)
    assert r1.status_code == 200
    assert r2.status_code == 200

    t1 = r1.json()["token"]
    t2 = r2.json()["token"]
    assert t1 != t2

    uid1 = uuid.UUID(decode_access_token(t1)["sub"])
    uid2 = uuid.UUID(decode_access_token(t2)["sub"])
    created_user_ids.extend([uid1, uid2])
    assert uid1 != uid2


# 13. Omitted budget remains NULL (no invented default budget)
def test_eval_token_omitted_budget_remains_null(created_user_ids):
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": "nonveg",
            "allergens": [],
            "city": "  New   Delhi ",
        },
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    uid = uuid.UUID(decode_access_token(token)["sub"])
    created_user_ids.append(uid)

    with SessionLocal() as db:
        db_user = UserRepository.get_by_id(db, uid)
        assert db_user is not None
        assert db_user.city == "New Delhi"
        assert db_user.default_budget is None
        assert db_user.allergens == []


# 7, 8, 9, 10, 11 & 12. Validation rejections
@pytest.mark.parametrize(
    "payload",
    [
        # Missing required fields
        {"allergens": [], "city": "Bengaluru"},
        {"diet": "veg", "city": "Bengaluru"},
        {"diet": "veg", "allergens": []},
        # Invalid diet
        {"diet": "vegan", "allergens": [], "city": "Bengaluru"},
        # Invalid allergen
        {"diet": "veg", "allergens": ["sesame"], "city": "Bengaluru"},
        # Empty / whitespace-only city
        {"diet": "veg", "allergens": [], "city": ""},
        {"diet": "veg", "allergens": [], "city": "   "},
        # Negative budget
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": -1},
        # Boolean budget
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": True},
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": False},
    ],
)
def test_eval_token_rejects_invalid_payloads(payload):
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 422

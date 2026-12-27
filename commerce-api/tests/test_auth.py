"""S2.2 registration, login, and bearer authentication integration tests."""

from __future__ import annotations

import sys
import uuid
from datetime import timedelta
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
from app.core.security import create_access_token, verify_password
from app.main import app
from app.models.user import User

client = TestClient(app)


@pytest.fixture()
def created_user_ids():
    ids: list[uuid.UUID] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()


def _unique_email(prefix: str = "diner") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@Example.COM"


# 1, 2 & 3. Registration, password hashing, and email normalization
def test_signup_success_hashes_password_and_normalizes_email(created_user_ids):
    raw_email = f"  {_unique_email('Signup')}  "
    expected_email = raw_email.strip().lower()
    raw_password = "StrongPassword123!"

    resp = client.post(
        "/api/auth/signup",
        json={
            "email": raw_email,
            "password": raw_password,
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanut", "dairy", "peanut"],
            "delivery_address": "100 Feet Rd, Indiranagar",
            "default_budget": 650,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert isinstance(data["access_token"], str) and len(data["access_token"]) > 20
    assert data["user"]["email"] == expected_email
    assert data["user"]["allergens"] == ["dairy", "peanut"]
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]

    uid = uuid.UUID(data["user"]["id"])
    created_user_ids.append(uid)

    with SessionLocal() as db:
        db_user = db.get(User, uid)
        assert db_user is not None
        assert db_user.email == expected_email
        assert db_user.password_hash is not None
        assert db_user.password_hash != raw_password
        assert db_user.password_hash.startswith("$2")
        assert verify_password(raw_password, db_user.password_hash)


# 4. Duplicate email rejection (including case variations)
def test_signup_rejects_duplicate_and_case_variant_email(created_user_ids):
    base_email = f"dup-{uuid.uuid4().hex[:10]}@example.com"
    r1 = client.post(
        "/api/auth/signup",
        json={
            "email": base_email,
            "password": "Password123!",
            "city": "Mumbai",
            "diet": "nonveg",
        },
    )
    assert r1.status_code == 201
    created_user_ids.append(uuid.UUID(r1.json()["user"]["id"]))

    r2 = client.post(
        "/api/auth/signup",
        json={
            "email": f"  {base_email.upper()}  ",
            "password": "AnotherPassword123!",
            "city": "Delhi",
            "diet": "veg",
        },
    )
    assert r2.status_code == 409


# 5, 6 & 7. Login success, wrong password, and unknown email
def test_login_success_and_generic_failures(created_user_ids):
    email = f"login-{uuid.uuid4().hex[:10]}@Example.com"
    password = "CorrectHorse99!"
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": password,
            "city": "Pune",
            "diet": "jain",
        },
    )
    assert signup.status_code == 201
    created_user_ids.append(uuid.UUID(signup.json()["user"]["id"]))

    ok = client.post(
        "/api/auth/login",
        json={"email": f" {email.lower()} ", "password": password},
    )
    assert ok.status_code == 200
    assert ok.json()["token_type"] == "bearer"
    assert ok.json()["user"]["email"] == email.lower()

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!"},
    )
    unknown = client.post(
        "/api/auth/login",
        json={"email": f"missing-{uuid.uuid4().hex[:8]}@example.com", "password": password},
    )
    assert bad_pw.status_code == 401
    assert unknown.status_code == 401
    # Must not reveal whether the email exists
    assert bad_pw.json()["error"] == unknown.json()["error"]


# Helper test app using the real production get_current_user dependency
def _protected_test_client() -> TestClient:
    probe_app = FastAPI()

    @probe_app.post("/_test/whoami")
    def whoami(
        body: dict[str, str] | None = None,
        current_user: User = Depends(get_current_user),
    ):
        # Intentionally ignore any body-supplied user_id to verify principal derivation
        return {
            "principal_id": str(current_user.id),
            "is_eval": current_user.is_eval,
            "ignored_client_user_id": (body or {}).get("user_id"),
        }

    return TestClient(probe_app)


# 8, 9, 10, 11 & 12. Bearer token enforcement & principal derivation
def test_bearer_dependency_rejects_missing_invalid_and_expired_tokens(created_user_ids):
    probe = _protected_test_client()

    # Missing token
    r_missing = probe.post("/_test/whoami", json={})
    assert r_missing.status_code == 401

    # Malformed / tampered token
    r_invalid = probe.post(
        "/_test/whoami",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
        json={},
    )
    assert r_invalid.status_code == 401

    # Non-bearer scheme
    r_scheme = probe.post(
        "/_test/whoami",
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
        json={},
    )
    assert r_scheme.status_code == 401

    # Create real user to test expired and valid tokens
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": _unique_email("principal"),
            "password": "ValidPassword123!",
            "city": "Hyderabad",
            "diet": "eggetarian",
        },
    )
    assert signup.status_code == 201
    uid = uuid.UUID(signup.json()["user"]["id"])
    created_user_ids.append(uid)
    valid_token = signup.json()["access_token"]

    # Expired token
    expired_token, _ = create_access_token(uid, expires_delta=timedelta(seconds=-5))
    r_expired = probe.post(
        "/_test/whoami",
        headers={"Authorization": f"Bearer {expired_token}"},
        json={},
    )
    assert r_expired.status_code == 401

    # Valid token resolves exact principal regardless of spoofed user_id in request
    spoofed_id = str(uuid.uuid4())
    r_ok = probe.post(
        "/_test/whoami",
        headers={"Authorization": f"Bearer {valid_token}"},
        json={"user_id": spoofed_id},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["principal_id"] == str(uid)
    assert r_ok.json()["is_eval"] is False


def test_shared_dependency_resolves_eval_user_without_separate_auth_path(created_user_ids):
    eval_uid = uuid.uuid4()
    with SessionLocal() as db:
        db.add(User(id=eval_uid, is_eval=True, city="Chennai", diet="veg", default_budget=500))
        db.commit()
    created_user_ids.append(eval_uid)

    eval_token, _ = create_access_token(eval_uid, is_eval=True)
    probe = _protected_test_client()
    resp = probe.post(
        "/_test/whoami",
        headers={"Authorization": f"Bearer {eval_token}"},
        json={"user_id": str(uuid.uuid4())},
    )
    assert resp.status_code == 200
    assert resp.json()["principal_id"] == str(eval_uid)
    assert resp.json()["is_eval"] is True


def test_logout_revokes_token_immediately(created_user_ids):
    email = _unique_email("logout")
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "LogoutPass123!",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    assert signup.status_code == 201
    uid = uuid.UUID(signup.json()["user"]["id"])
    created_user_ids.append(uid)
    token = signup.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Valid before logout
    assert client.get("/api/me", headers=headers).status_code == 200

    # Logout succeeds
    lo = client.post("/api/auth/logout", headers=headers)
    assert lo.status_code == 200
    assert lo.json() == {"status": "logged_out"}

    # Token is now rejected on protected routes and repeat logout
    assert client.get("/api/me", headers=headers).status_code == 401
    assert client.get("/api/cart", headers=headers).status_code == 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 401

    # Fresh login issues a new usable token
    relogin = client.post(
        "/api/auth/login",
        json={"email": email, "password": "LogoutPass123!"},
    )
    assert relogin.status_code == 200
    new_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}
    assert client.get("/api/me", headers=new_headers).status_code == 200

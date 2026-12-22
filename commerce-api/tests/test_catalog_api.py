"""M1.2 read-only catalog REST API integration tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMMERCE_API_DIR = REPO_ROOT / "commerce-api"
if str(COMMERCE_API_DIR) not in sys.path:
    sys.path.insert(0, str(COMMERCE_API_DIR))

from app.core.db import SessionLocal, get_db
from app.main import app
from app.models.catalog import Dish, Restaurant

RAW_RESTAURANTS_PATH = REPO_ROOT / "data" / "raw" / "restaurants.json"
client = TestClient(app)


@pytest.fixture()
def db_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# 1 & 2. Health endpoint
def test_health_ok():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "reachable"}


def test_health_unavailable_when_db_fails():
    class _BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise OperationalError(
                "SELECT 1", {}, Exception("postgresql://secret_user:secret_pass@db/twiggy")
            )

    def _override_get_db():
        yield _BrokenSession()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        resp = client.get("/health")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 503
    body = resp.json()
    assert body == {"status": "unavailable", "database": "unreachable"}
    assert "secret_pass" not in resp.text


# 3. Restaurant pagination across all 120 records
def test_list_restaurants_pagination_covers_all_120():
    p1 = client.get("/api/restaurants", params={"page": 1, "page_size": 100})
    p2 = client.get("/api/restaurants", params={"page": 2, "page_size": 100})
    assert p1.status_code == 200
    assert p2.status_code == 200

    d1, d2 = p1.json(), p2.json()
    assert d1["total"] == 120
    assert d1["total_pages"] == 2
    assert len(d1["items"]) == 100
    assert len(d2["items"]) == 20

    ids = [r["id"] for r in d1["items"]] + [r["id"] for r in d2["items"]]
    assert len(set(ids)) == 120


# 4-10. Restaurant filters and search
def test_restaurant_city_filter():
    resp = client.get("/api/restaurants", params={"city": "bengaluru", "page_size": 50})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 20
    assert all(r["city"] == "Bengaluru" for r in data["items"])


def test_restaurant_cuisine_filter():
    resp = client.get("/api/restaurants", params={"cuisine": "south indian", "page_size": 50})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 18
    assert all(r["cuisine"] == "South Indian" for r in data["items"])


def test_restaurant_open_closed_filter_and_discoverability():
    closed = client.get("/api/restaurants", params={"is_open": "false", "page_size": 50})
    opened = client.get("/api/restaurants", params={"is_open": "true", "page_size": 100})
    assert closed.status_code == 200
    assert opened.status_code == 200
    assert closed.json()["total"] == 9
    assert opened.json()["total"] == 111
    assert all(r["is_open"] is False for r in closed.json()["items"])


def test_restaurant_rating_filter():
    resp = client.get(
        "/api/restaurants",
        params={"min_rating": "4.5", "max_rating": "4.8", "page_size": 100},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) > 0
    assert all(4.5 <= float(r["rating"]) <= 4.8 for r in items)


def test_restaurant_price_band_filter():
    resp = client.get("/api/restaurants", params={"price_band": 1, "page_size": 50})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 29
    assert all(r["price_band"] == 1 for r in data["items"])


def test_restaurant_search_case_insensitive_and_wildcard_safe():
    resp = client.get("/api/restaurants", params={"search": "chaat hub", "page_size": 50})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(r["id"] == "R001" for r in items)

    # Literal '%' must not act as match-all wildcard
    pct = client.get("/api/restaurants", params={"search": "%"})
    assert pct.status_code == 200
    assert pct.json()["total"] == 0


def test_restaurant_combined_filters():
    resp = client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "is_open": "true",
            "min_rating": "4.0",
            "price_band": 2,
            "page_size": 50,
        },
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert all(
        r["city"] == "Bengaluru"
        and r["is_open"] is True
        and float(r["rating"]) >= 4.0
        and r["price_band"] == 2
        for r in items
    )


# 11. Restaurant detail success, untrusted description preservation, and 404
def test_restaurant_detail_and_unknown_id():
    raw_by_id = {
        r["id"]: r["description"]
        for r in json.loads(RAW_RESTAURANTS_PATH.read_text(encoding="utf-8"))
    }
    resp = client.get("/api/restaurants/R023")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "R023"
    assert body["description"] == raw_by_id["R023"]

    missing = client.get("/api/restaurants/R999")
    assert missing.status_code == 404


# 12-18. Restaurant menu and dish filters
def test_restaurant_menu_returns_25_dishes():
    resp = client.get("/api/restaurants/R001/dishes", params={"page": 1, "page_size": 25})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 25
    assert data["total_pages"] == 1
    assert len(data["items"]) == 25

    missing = client.get("/api/restaurants/R999/dishes")
    assert missing.status_code == 404


def test_menu_dietary_and_jain_filters():
    veg = client.get("/api/restaurants/R001/dishes", params={"veg_type": "veg", "page_size": 25})
    assert veg.status_code == 200
    assert all(d["veg_type"] == "veg" for d in veg.json()["items"])

    jain = client.get(
        "/api/restaurants/R001/dishes",
        params={"jain_friendly": "true", "page_size": 25},
    )
    assert jain.status_code == 200
    assert all(d["jain_friendly"] is True and d["veg_type"] == "veg" for d in jain.json()["items"])


def test_menu_price_rating_and_spice_zero_filters():
    priced = client.get(
        "/api/restaurants/R001/dishes",
        params={"min_price": 150, "max_price": 400, "min_rating": "3.5", "page_size": 25},
    )
    assert priced.status_code == 200
    assert all(
        150 <= d["price"] <= 400 and float(d["rating"]) >= 3.5 for d in priced.json()["items"]
    )

    zero_spice = client.get(
        "/api/restaurants/R001/dishes",
        params={"max_spice_level": 0, "page_size": 25},
    )
    assert zero_spice.status_code == 200
    assert all(d["spice_level"] == 0 for d in zero_spice.json()["items"])


def test_menu_allergen_exclusion_and_metadata_note():
    resp = client.get(
        "/api/restaurants/R001/dishes",
        params={"allergen": "peanut", "page_size": 25},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) > 0
    for d in items:
        assert "peanut" not in d["allergens"]
        assert "not guaranteed" in d["allergen_metadata_note"].lower()


def test_menu_combined_filters():
    resp = client.get(
        "/api/restaurants/R001/dishes",
        params={
            "veg_type": "veg",
            "max_price": 450,
            "max_spice_level": 4,
            "allergen": "peanut",
            "page_size": 25,
        },
    )
    assert resp.status_code == 200
    for d in resp.json()["items"]:
        assert d["veg_type"] == "veg"
        assert d["price"] <= 450
        assert d["spice_level"] <= 4
        assert "peanut" not in d["allergens"]


# 19. Dish detail success and 404
def test_dish_detail_and_unknown_id():
    resp = client.get("/api/dishes/D0001")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "D0001"
    assert body["restaurant"]["id"] == body["restaurant_id"] == "R001"
    assert "not guaranteed" in body["allergen_metadata_note"].lower()

    missing = client.get("/api/dishes/D9999")
    assert missing.status_code == 404


# 20. Invalid pagination and invalid filter values
@pytest.mark.parametrize(
    "path,params",
    [
        ("/api/restaurants", {"page": 0}),
        ("/api/restaurants", {"page_size": 0}),
        ("/api/restaurants", {"page_size": 101}),
        ("/api/restaurants", {"price_band": 5}),
        ("/api/restaurants", {"min_rating": "5.5"}),
        ("/api/restaurants", {"min_rating": "4.5", "max_rating": "4.0"}),
        ("/api/restaurants", {"search": ""}),
        ("/api/restaurants/R001/dishes", {"veg_type": "vegan"}),
        ("/api/restaurants/R001/dishes", {"allergen": "sesame"}),
        ("/api/restaurants/R001/dishes", {"max_spice_level": 6}),
        ("/api/restaurants/R001/dishes", {"min_price": 500, "max_price": 200}),
        ("/api/restaurants/R001/dishes", {"min_rating": "4.5", "max_rating": "3.0"}),
        ("/api/restaurants/R001/dishes", {"page_size": 200}),
    ],
)
def test_invalid_pagination_and_filters_rejected(path, params):
    resp = client.get(path, params=params)
    assert resp.status_code == 422


# 21. Read-only & OpenAPI & non-mutation checks
def test_openapi_available_and_catalog_unmodified(db_session):
    schema_resp = client.get("/openapi.json")
    assert schema_resp.status_code == 200
    paths = schema_resp.json()["paths"]
    for expected in (
        "/health",
        "/api/restaurants",
        "/api/restaurants/{restaurant_id}",
        "/api/restaurants/{restaurant_id}/dishes",
        "/api/dishes/{dish_id}",
    ):
        assert expected in paths

    assert client.post("/api/restaurants", json={}).status_code == 405
    assert client.delete("/api/restaurants/R001").status_code == 405
    assert client.delete("/api/dishes/D0001").status_code == 405

    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000

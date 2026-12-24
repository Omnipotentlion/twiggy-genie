"""S4 integration tests using the official MCP Python SDK Streamable HTTP client."""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import anyio
import httpx
import httpx2
import jwt
import pytest
import uvicorn

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MCP_DIR = REPO_ROOT / "mcp-server"
COMMERCE_DIR = REPO_ROOT / "commerce-api"

# Ensure mcp-server's `app` package wins for `from app.main import app`
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.client import CommerceAPIClient, set_commerce_client_override
from app.config import get_settings
from app.main import create_app

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_token(
    sub: str,
    *,
    is_eval: bool = True,
    token_type: str = "access",
    expires_delta: timedelta = timedelta(minutes=15),
    secret: str | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub,
        "is_eval": is_eval,
        "type": token_type,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    return jwt.encode(
        payload,
        secret if secret is not None else settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def _extract_tool_json(result: Any) -> dict[str, Any]:
    if getattr(result, "structuredContent", None):
        data = result.structuredContent
        if isinstance(data, dict) and "result" in data and len(data) == 1 and isinstance(data["result"], dict):
            return data["result"]
        if isinstance(data, dict):
            return data
    if result.content:
        text = getattr(result.content[0], "text", "")
        if text:
            return json.loads(text)
    raise AssertionError(f"Could not extract JSON from MCP tool result: {result!r}")


def _load_commerce_api_and_db() -> tuple[Any, Any, Any]:
    """Import commerce-api in an isolated namespace to avoid colliding with mcp-server `app`."""
    saved_app_modules = {
        k: v for k, v in sys.modules.items() if k == "app" or k.startswith("app.")
    }
    for k in list(saved_app_modules):
        del sys.modules[k]
    sys.path.insert(0, str(COMMERCE_DIR))
    try:
        from app.main import app as commerce_app
        from app.core.db import SessionLocal as CommerceSessionLocal
        from app.models.commerce import CheckoutConfirmation, Order
        from app.models.user import User

        return commerce_app, CommerceSessionLocal, (User, Order, CheckoutConfirmation)
    finally:
        sys.path.remove(str(COMMERCE_DIR))
        for k in list(sys.modules):
            if k == "app" or k.startswith("app."):
                del sys.modules[k]
        sys.modules.update(saved_app_modules)


@pytest.fixture(scope="module")
def mcp_test_env():
    commerce_app, CommerceSessionLocal, models = _load_commerce_api_and_db()
    transport = httpx.ASGITransport(app=commerce_app)
    set_commerce_client_override(
        CommerceAPIClient(base_url="http://commerce.test", transport=transport)
    )

    port = _free_port()
    mcp_app = create_app()
    config = uvicorn.Config(mcp_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("MCP test server failed to start.")

    try:
        yield {
            "base_url": base_url,
            "mcp_url": f"{base_url}/mcp",
            "commerce_app": commerce_app,
            "SessionLocal": CommerceSessionLocal,
            "models": models,
        }
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        set_commerce_client_override(None)


async def _issue_eval_token(commerce_app: Any, *, diet: str = "veg", allergens: list[str] | None = None, budget: int = 5000) -> str:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=commerce_app),
        base_url="http://commerce.test",
    ) as client:
        resp = await client.post(
            "/api/eval/token",
            json={"diet": diet, "allergens": allergens or [], "city": "Bengaluru", "budget": budget},
        )
        assert resp.status_code == 200
        return resp.json()["token"]


async def _with_mcp_session(mcp_url: str, token: str, fn):
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}
    ) as http_client:
        async with streamable_http_client(mcp_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)


def test_mcp_auth_rejects_missing_invalid_expired_wrong_type_and_bad_sub(mcp_test_env):
    mcp_url = mcp_test_env["mcp_url"]
    health = httpx.get(f"{mcp_test_env['base_url']}/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1.0"},
        },
    }

    bad_headers = [
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {_make_token(str(uuid.uuid4()), secret='wrong-secret-key-at-least-32-bytes-long')}"},
        {"Authorization": f"Bearer {_make_token(str(uuid.uuid4()), expires_delta=timedelta(seconds=-10))}"},
        {"Authorization": f"Bearer {_make_token(str(uuid.uuid4()), token_type='refresh')}"},
        {"Authorization": f"Bearer {_make_token('not-a-uuid')}"},
    ]
    for headers in bad_headers:
        resp = httpx.post(mcp_url, json=init_body, headers=headers)
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "AUTH_REQUIRED"


def test_mcp_tool_discovery_and_end_to_end_order_lifecycle(mcp_test_env):
    async def _run():
        token_a = await _issue_eval_token(mcp_test_env["commerce_app"])
        token_b = await _issue_eval_token(mcp_test_env["commerce_app"])

        async def _workflow(session: ClientSession):
            # Discover all 8 required tools
            listed = await session.list_tools()
            tool_names = {t.name for t in listed.tools}
            assert tool_names == EXPECTED_TOOLS

            # 1. search_restaurants
            restaurants = _extract_tool_json(
                await session.call_tool("search_restaurants", {"city": "Bengaluru", "open_only": True, "page_size": 5})
            )
            assert restaurants["total"] >= 1
            rid = restaurants["items"][0]["id"]

            # 2. get_menu
            menu = _extract_tool_json(
                await session.call_tool("get_menu", {"restaurant_id": rid, "veg_type": "veg", "page_size": 5})
            )
            assert menu["restaurant"]["id"] == rid
            assert len(menu["menu"]["items"]) >= 1
            dish_id = menu["menu"]["items"][0]["id"]

            # 3. add_to_cart (rejecting spoofed user_id is also handled by schema / never trusted)
            added = _extract_tool_json(
                await session.call_tool("add_to_cart", {"dish_id": dish_id, "quantity": 1})
            )
            assert added["item_count"] == 1

            # 4. view_cart
            viewed = _extract_tool_json(await session.call_tool("view_cart", {}))
            assert viewed["item_count"] == 1
            assert viewed["items"][0]["dish_id"] == dish_id

            # 5. preview_order
            preview = _extract_tool_json(await session.call_tool("preview_order", {}))
            conf_token = preview["confirmation_token"]
            assert conf_token

            # 6a. Invalid confirmation rejected
            bad = _extract_tool_json(
                await session.call_tool("place_order", {"confirmation_token": "bogus-token"})
            )
            assert bad["error"]["code"] == "CONFIRMATION_REQUIRED"

            # 6b. Valid confirmation places order
            placed = _extract_tool_json(
                await session.call_tool("place_order", {"confirmation_token": conf_token})
            )
            order_id = placed["id"]
            assert placed["status"] == "PLACED"

            # 6c. Replayed confirmation rejected
            replayed = _extract_tool_json(
                await session.call_tool("place_order", {"confirmation_token": conf_token})
            )
            assert replayed["error"]["code"] == "CONFIRMATION_REPLAYED"

            # 7. track_order
            tracked = _extract_tool_json(
                await session.call_tool("track_order", {"order_id": order_id})
            )
            assert tracked["id"] == order_id
            assert tracked["status"] == "PLACED"
            assert "rider" not in tracked

            return order_id

        order_id = await _with_mcp_session(mcp_test_env["mcp_url"], token_a, _workflow)

        # User isolation: User B sees empty cart and cannot track/cancel User A's order
        async def _isolation(session: ClientSession):
            cart_b = _extract_tool_json(await session.call_tool("view_cart", {}))
            assert cart_b["items"] == []

            track_b = _extract_tool_json(
                await session.call_tool("track_order", {"order_id": order_id})
            )
            assert track_b["error"]["code"] == "FORBIDDEN"

            cancel_b = _extract_tool_json(
                await session.call_tool("cancel_order", {"order_id": order_id})
            )
            assert cancel_b["error"]["code"] == "FORBIDDEN"

        await _with_mcp_session(mcp_test_env["mcp_url"], token_b, _isolation)

        # 8. User A cancels own order
        async def _cancel(session: ClientSession):
            cancelled = _extract_tool_json(
                await session.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP test"})
            )
            assert cancelled["status"] == "CANCELLED"

        await _with_mcp_session(mcp_test_env["mcp_url"], token_a, _cancel)

    anyio.run(_run)

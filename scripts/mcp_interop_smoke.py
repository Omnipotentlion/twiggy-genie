"""Independent MCP Interoperability Smoke Test Script.

Connects directly to the live Twiggy Remote MCP Server (Streamable HTTP at /mcp)
using the official MCP Python SDK (completely independent of genie-agent).
Verifies protocol init, tool discovery (8 tools), all 8 tools, Bearer auth,
cross-user isolation, and confirmation lifecycle safety.

Usage:
    python scripts/mcp_interop_smoke.py
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import anyio
import httpx
import httpx2
import jwt
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

MCP_URL = os.environ.get("MCP_SERVER_URL", "http://localhost:8001/mcp")
COMMERCE_URL = os.environ.get("COMMERCE_API_BASE_URL", "http://localhost:8000")
RESULTS_PATH = Path(__file__).resolve().parent.parent / "evaluations" / "mcp_interop_results.json"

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


def _extract_json(result: Any) -> dict[str, Any]:
    sc = getattr(result, "structuredContent", None)
    if isinstance(sc, dict):
        if "result" in sc and len(sc) == 1 and isinstance(sc["result"], dict):
            return sc["result"]
        return sc
    content = getattr(result, "content", None) or []
    if content:
        text = getattr(content[0], "text", "")
        if text:
            return json.loads(text)
    return {}


def _issue_eval_token(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: int = 2000) -> str:
    resp = httpx.post(
        f"{COMMERCE_URL}/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
        timeout=10.0,
    )
    resp.raise_for_status()
    return resp.json()["token"]


async def _call_tracked(
    session: ClientSession,
    name: str,
    args: dict[str, Any],
    metrics: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    res = await session.call_tool(name, args)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    data = _extract_json(res)
    metrics["tool_calls_attempted"] += 1
    metrics["latencies_ms"].append(dt_ms)
    is_err = isinstance(data.get("error"), dict) or bool(getattr(res, "isError", False))
    if is_err:
        metrics["tool_calls_failed"] += 1
    else:
        metrics["tool_calls_succeeded"] += 1
    metrics["tool_results"].append(
        {
            "tool": name,
            "ok": not is_err,
            "error_code": data.get("error", {}).get("code") if isinstance(data.get("error"), dict) else None,
            "latency_ms": round(dt_ms, 2),
        }
    )
    return data


async def main() -> None:
    metrics: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mcp_url": MCP_URL,
        "client_sdk": f"mcp=={importlib.metadata.version('mcp')}",
        "transport": "Streamable HTTP",
        "tools_discovered": 0,
        "discovered_tool_names": [],
        "tool_calls_attempted": 0,
        "tool_calls_succeeded": 0,
        "tool_calls_failed": 0,
        "auth_failures_rejected": 0,
        "cross_user_attempts_rejected": 0,
        "confirmation_safety_checks_passed": 0,
        "latencies_ms": [],
        "tool_results": [],
    }

    # 1. Auth rejection checks (no token, malformed, bad signature, expired)
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "independent-smoke", "version": "1.0"},
        },
    }
    now = datetime.now(timezone.utc)
    bad_sig = jwt.encode(
        {"sub": str(uuid.uuid4()), "is_eval": True, "type": "access", "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=5)).timestamp())},
        "definitely-wrong-secret-key-at-least-32-bytes",
        algorithm="HS256",
    )
    expired_tok = jwt.encode(
        {"sub": str(uuid.uuid4()), "is_eval": True, "type": "access", "iat": int((now - timedelta(minutes=10)).timestamp()), "exp": int((now - timedelta(minutes=5)).timestamp())},
        os.environ.get("JWT_SECRET_KEY", "dev-only-insecure-secret-change-in-production-32bytes"),
        algorithm="HS256",
    )
    for hdrs in [
        {},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {bad_sig}"},
        {"Authorization": f"Bearer {expired_tok}"},
    ]:
        r = httpx.post(MCP_URL, json=init_body, headers=hdrs, timeout=5.0)
        assert r.status_code == 401, f"Expected 401 for {hdrs.keys()}, got {r.status_code}"
        metrics["auth_failures_rejected"] += 1

    token_a = _issue_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru", budget=2000)
    token_b = _issue_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=2000)

    # 2. User A: discover tools + exercise all 8 tools + safety checks
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token_a}"}) as http_a:
        async with streamable_http_client(MCP_URL, http_client=http_a) as (read, write):
            async with ClientSession(read, write) as session_a:
                init_res = await session_a.initialize()
                metrics["protocol_version"] = getattr(init_res, "protocolVersion", None)

                listed = await session_a.list_tools()
                names = sorted(t.name for t in listed.tools)
                metrics["discovered_tool_names"] = names
                metrics["tools_discovered"] = len(names)
                assert set(names) == EXPECTED_TOOLS, f"Tool mismatch: {names}"

                # search_restaurants
                rests = await _call_tracked(session_a, "search_restaurants", {"city": "Bengaluru", "open_only": True, "page_size": 5}, metrics)
                assert rests["total"] >= 1
                rid = rests["items"][0]["id"]

                # get_menu (valid + empty-id error)
                menu = await _call_tracked(session_a, "get_menu", {"restaurant_id": rid, "veg_type": "veg", "exclude_allergen": "peanut", "page_size": 5}, metrics)
                assert len(menu["menu"]["items"]) >= 1
                dish_id = menu["menu"]["items"][0]["id"]

                bad_menu = await _call_tracked(session_a, "get_menu", {"restaurant_id": "   "}, metrics)
                assert bad_menu["error"]["code"] == "VALIDATION_ERROR"

                # add_to_cart + view_cart
                added = await _call_tracked(session_a, "add_to_cart", {"dish_id": dish_id, "quantity": 1}, metrics)
                assert added["item_count"] == 1
                cart_a = await _call_tracked(session_a, "view_cart", {}, metrics)
                assert cart_a["item_count"] == 1

                # preview_order (first) -> mutate cart -> old token must fail (CART_CHANGED)
                prev1 = await _call_tracked(session_a, "preview_order", {}, metrics)
                tok1 = prev1["confirmation_token"]

                # Invalid confirmation token
                bad_place = await _call_tracked(session_a, "place_order", {"confirmation_token": "invalid-token"}, metrics)
                assert bad_place["error"]["code"] == "CONFIRMATION_REQUIRED"
                metrics["confirmation_safety_checks_passed"] += 1

                # Mutate cart -> stale token rejected
                await _call_tracked(session_a, "add_to_cart", {"dish_id": dish_id, "quantity": 1}, metrics)
                stale_place = await _call_tracked(session_a, "place_order", {"confirmation_token": tok1}, metrics)
                assert stale_place["error"]["code"] == "CART_CHANGED"
                metrics["confirmation_safety_checks_passed"] += 1

                # Fresh preview -> place order -> replay rejected
                prev2 = await _call_tracked(session_a, "preview_order", {}, metrics)
                tok2 = prev2["confirmation_token"]
                placed = await _call_tracked(session_a, "place_order", {"confirmation_token": tok2}, metrics)
                assert placed["status"] == "PLACED"
                order_id = placed["id"]
                metrics["confirmation_safety_checks_passed"] += 1

                replay = await _call_tracked(session_a, "place_order", {"confirmation_token": tok2}, metrics)
                assert replay["error"]["code"] == "CONFIRMATION_REPLAYED"
                metrics["confirmation_safety_checks_passed"] += 1

                # track_order
                tracked = await _call_tracked(session_a, "track_order", {"order_id": order_id}, metrics)
                assert tracked["status"] == "PLACED"

    # 3. User B: cross-user isolation checks
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token_b}"}) as http_b:
        async with streamable_http_client(MCP_URL, http_client=http_b) as (read, write):
            async with ClientSession(read, write) as session_b:
                await session_b.initialize()
                cart_b = await _call_tracked(session_b, "view_cart", {}, metrics)
                assert cart_b["items"] == []
                metrics["cross_user_attempts_rejected"] += 1

                track_b = await _call_tracked(session_b, "track_order", {"order_id": order_id}, metrics)
                assert track_b["error"]["code"] == "FORBIDDEN"
                metrics["cross_user_attempts_rejected"] += 1

                cancel_b = await _call_tracked(session_b, "cancel_order", {"order_id": order_id}, metrics)
                assert cancel_b["error"]["code"] == "FORBIDDEN"
                metrics["cross_user_attempts_rejected"] += 1

    # 4. User A: cancel own order
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token_a}"}) as http_a2:
        async with streamable_http_client(MCP_URL, http_client=http_a2) as (read, write):
            async with ClientSession(read, write) as session_a2:
                await session_a2.initialize()
                cancelled = await _call_tracked(session_a2, "cancel_order", {"order_id": order_id, "reason": "Interop smoke test"}, metrics)
                assert cancelled["status"] == "CANCELLED"

    latencies = metrics.pop("latencies_ms")
    metrics["avg_tool_latency_ms"] = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    anyio.run(main)

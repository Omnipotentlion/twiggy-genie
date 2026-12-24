"""Order MCP tools: preview_order, place_order, track_order, cancel_order."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from app.client import CommerceAPIError, get_commerce_client


def register_order_tools(mcp: MCPServer) -> None:
    @mcp.tool(
        name="preview_order",
        description=(
            "Preview the authenticated user's active cart before placing an order. "
            "Revalidates restaurant availability, diet, and allergens; returns pricing breakdown, "
            "ETA (with approximate indicator), delivery address, warnings, approval requirements, "
            "expiry, and a one-time confirmation_token. Does NOT place an order."
        ),
    )
    async def preview_order() -> dict[str, Any]:
        try:
            return await get_commerce_client().request("POST", "/api/orders/preview")
        except CommerceAPIError as exc:
            return exc.to_dict()

    @mcp.tool(
        name="place_order",
        description=(
            "Mutating. Place an order ONLY after calling preview_order and receiving explicit "
            "user approval. Requires the exact one-time confirmation_token returned by preview_order. "
            "Set budget_approved=true only after explicit user approval when budget is exceeded. "
            "Set high_value_approved=true only after renewed explicit user approval when required. "
            "Never invent or reuse confirmation tokens."
        ),
    )
    async def place_order(
        confirmation_token: str,
        budget_approved: bool = False,
        high_value_approved: bool = False,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "confirmation_token": confirmation_token,
            "budget_approved": budget_approved,
            "high_value_approved": high_value_approved,
        }
        try:
            return await get_commerce_client().request("POST", "/api/orders", json_body=body)
        except CommerceAPIError as exc:
            return exc.to_dict()

    @mcp.tool(
        name="track_order",
        description=(
            "Read-only. Retrieve actual status, snapshot items, pricing, ETA, and lifecycle events "
            "for an order belonging to the authenticated user. Does not fabricate rider location or details."
        ),
    )
    async def track_order(order_id: str) -> dict[str, Any]:
        oid = order_id.strip()
        if not oid:
            return {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "order_id cannot be empty.",
                    "status_code": 422,
                    "details": {},
                }
            }
        try:
            return await get_commerce_client().request("GET", f"/api/orders/{oid}")
        except CommerceAPIError as exc:
            return exc.to_dict()

    @mcp.tool(
        name="cancel_order",
        description=(
            "Mutating. Request cancellation of an order belonging to the authenticated user. "
            "Only eligible in PLACED or ACCEPTED status; the backend enforces allowed transitions."
        ),
    )
    async def cancel_order(
        order_id: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        oid = order_id.strip()
        if not oid:
            return {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "order_id cannot be empty.",
                    "status_code": 422,
                    "details": {},
                }
            }
        body: dict[str, Any] | None = {"reason": reason} if reason is not None else None
        try:
            return await get_commerce_client().request(
                "POST",
                f"/api/orders/{oid}/cancel",
                json_body=body,
            )
        except CommerceAPIError as exc:
            return exc.to_dict()

"""Cart management MCP tools: add_to_cart, view_cart."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from app.client import CommerceAPIError, get_commerce_client


def register_cart_tools(mcp: MCPServer) -> None:
    @mcp.tool(
        name="add_to_cart",
        description=(
            "Mutating. Add a dish (by dish_id, e.g. 'D0001') to the authenticated user's cart. "
            "Quantity must be a positive integer (>= 1). Optional customizations must be a JSON object. "
            "Single-restaurant rule is enforced by the backend; if CART_RESTAURANT_CONFLICT is returned, "
            "ask the user for explicit confirmation before calling again with replace_cart=true, "
            "expected_cart_version, and expected_restaurant_id. "
            "User identity is derived from the bearer token; never supply user_id."
        ),
    )
    async def add_to_cart(
        dish_id: str,
        quantity: int = 1,
        customizations: dict[str, Any] | None = None,
        replace_cart: bool = False,
        expected_cart_version: int | None = None,
        expected_restaurant_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "dish_id": dish_id,
            "quantity": quantity,
            "customizations": customizations or {},
            "replace_cart": replace_cart,
        }
        if expected_cart_version is not None:
            body["expected_cart_version"] = expected_cart_version
        if expected_restaurant_id is not None:
            body["expected_restaurant_id"] = expected_restaurant_id
        try:
            return await get_commerce_client().request("POST", "/api/cart/items", json_body=body)
        except CommerceAPIError as exc:
            return exc.to_dict()

    @mcp.tool(
        name="view_cart",
        description=(
            "Read-only. Return the authenticated user's current cart, items, subtotal, "
            "cart version, saved budget status, and dietary/allergen warnings."
        ),
    )
    async def view_cart() -> dict[str, Any]:
        try:
            return await get_commerce_client().request("GET", "/api/cart")
        except CommerceAPIError as exc:
            return exc.to_dict()

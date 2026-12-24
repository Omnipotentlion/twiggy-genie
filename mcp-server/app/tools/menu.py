"""Menu retrieval MCP tool: get_menu."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from app.client import CommerceAPIError, get_commerce_client

VegType = Literal["veg", "egg", "nonveg"]
AllergenTag = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


def register_menu_tools(mcp: MCPServer) -> None:
    @mcp.tool(
        name="get_menu",
        description=(
            "Read-only. Retrieve restaurant metadata and its paginated dish menu by restaurant_id "
            "(for example 'R001'). Supports optional dietary (veg_type, jain_friendly), price, "
            "rating, max_spice_level (0-5), allergen exclusion, and search filters. "
            "An empty allergens list means no allergen was listed, NOT proof of cross-contact safety."
        ),
    )
    async def get_menu(
        restaurant_id: str,
        veg_type: VegType | None = None,
        jain_friendly: bool | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        min_rating: float | None = None,
        max_rating: float | None = None,
        max_spice_level: int | None = None,
        exclude_allergen: AllergenTag | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        rid = restaurant_id.strip()
        if not rid:
            return {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "restaurant_id cannot be empty.",
                    "status_code": 422,
                    "details": {},
                }
            }
        client = get_commerce_client()
        try:
            restaurant = await client.request("GET", f"/api/restaurants/{rid}")
            dishes = await client.request(
                "GET",
                f"/api/restaurants/{rid}/dishes",
                params={
                    "veg_type": veg_type,
                    "jain_friendly": jain_friendly,
                    "min_price": min_price,
                    "max_price": max_price,
                    "min_rating": min_rating,
                    "max_rating": max_rating,
                    "max_spice_level": max_spice_level,
                    "allergen": exclude_allergen,
                    "search": search,
                    "page": page,
                    "page_size": page_size,
                },
            )
            return {"restaurant": restaurant, "menu": dishes}
        except CommerceAPIError as exc:
            return exc.to_dict()

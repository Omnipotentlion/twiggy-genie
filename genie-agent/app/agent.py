
"""Bounded tool-calling orchestrator enforcing MCP-only access and confirmation safety."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import get_settings
from app.gemini import GeminiClient
from app.mcp_client import (
    DiscoveredTool,
    EXPECTED_TOOLS,
    MCPClientError,
    MCPClientManager,
)
from app.schemas import ChatResponse, ToolActivity
from app.sessions import ConversationSession, SessionStore


ALLERGEN_ALIASES: dict[str, set[str]] = {
    "shellfish": {
        "shellfish", "prawn", "prawns", "shrimp", "crab",
        "lobster", "crayfish", "mussel", "mussels",
        "oyster", "oysters", "clam", "clams",
        "scallop", "scallops",
    },
    "peanut": {"peanut", "peanuts", "groundnut", "groundnuts"},
    "dairy": {
        "dairy", "milk", "cheese", "butter", "cream",
        "ghee", "paneer", "yogurt", "curd",
    },
    "egg": {"egg", "eggs"},
    "soy": {"soy", "soya", "soybean", "soybeans"},
    "gluten": {"gluten", "wheat", "barley", "rye"},
    "tree_nut": {
        "tree nut", "tree nuts", "almond", "almonds",
        "cashew", "cashews", "walnut", "walnuts",
        "pistachio", "pistachios", "hazelnut", "hazelnuts",
    },
}


def _normalise(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_")


def _get_menu_items(result: dict[str, Any]) -> list[dict[str, Any]]:
    menu = result.get("menu")
    if not isinstance(menu, dict):
        return []

    items = menu.get("items")
    if not isinstance(items, list):
        return []

    return [item for item in items if isinstance(item, dict)]


def _get_profile_constraints(profile: dict[str, Any]) -> tuple[str | None, set[str]]:
    """Extract dietary and allergen restrictions from authenticated profile."""
    diet_value = profile.get("diet")
    diet = _normalise(diet_value) if diet_value else None

    raw_allergens = profile.get("allergens") or []
    allergens = {
        _normalise(item)
        for item in raw_allergens
        if isinstance(item, str) and item.strip()
    }

    return diet, allergens


async def _fetch_user_profile(
    bearer_token: str,
    commerce_api_base_url: str,
) -> dict[str, Any] | None:
    """
    Fetch the authenticated user's profile from Commerce API.

    Returns None when the profile cannot be retrieved. The caller must
    then fail closed for menu recommendations rather than assume no
    dietary restrictions exist.
    """
    url = f"{commerce_api_base_url.rstrip('/')}/api/me"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                url,
                headers={"Authorization": f"Bearer {bearer_token}"},
            )

        if not response.is_success:
            return None

        data = response.json()
        if not isinstance(data, dict):
            return None

        # Support either a direct profile response or a wrapped response.
        profile = data.get("profile", data)

        if not isinstance(profile, dict):
            return None
        if "diet" not in profile:
            return None
        if not isinstance(profile.get("allergens"), list):
            return None
        return profile

    except (httpx.HTTPError, ValueError, TypeError):
        return None


def _dish_conflicts_with_profile(
    dish: dict[str, Any],
    diet: str | None,
    user_allergens: set[str],
) -> tuple[bool, str | None]:
    """Return whether a dish conflicts with the user's saved restrictions."""
    veg_type = _normalise(dish.get("veg_type"))
    jain_friendly = dish.get("jain_friendly") is True

    if diet == "veg" and veg_type != "veg":
        return True, "diet"

    if diet == "jain" and (veg_type != "veg" or not jain_friendly):
        return True, "diet"

    if diet == "eggetarian" and veg_type not in {"veg", "egg"}:
        return True, "diet"

    if diet == "nonveg":
        # Non-vegetarian users may eat any dish unless an allergen conflicts.
        pass

    raw_dish_allergens = dish.get("allergens")

    if user_allergens:
        # Missing or empty metadata is not proof of allergen absence.
        if not isinstance(raw_dish_allergens, list) or not raw_dish_allergens:
            return True, "unknown_allergen_metadata"

        dish_allergens = {
            _normalise(item)
            for item in raw_dish_allergens
            if isinstance(item, str)
        }

        for user_allergen in user_allergens:
            aliases = ALLERGEN_ALIASES.get(user_allergen, {user_allergen})

            if dish_allergens.intersection(aliases):
                return True, "allergen"

            # Also handle catalog entries that use the canonical tag.
            if user_allergen in dish_allergens:
                return True, "allergen"

    return False, None


def _filter_menu_for_profile(
    result: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """
    Remove dishes that conflict with the authenticated user's profile
    before exposing menu data to Gemini.
    """
    diet, user_allergens = _get_profile_constraints(profile)

    menu = result.get("menu")
    if not isinstance(menu, dict):
        safe_result = dict(result)
        safe_result["menu"] = {"items": []}
        return safe_result, [
            "Menu response had an unexpected format. No dishes were exposed."
        ]


    items = menu.get("items")
    if not isinstance(items, list):
        safe_result = dict(result)
        safe_menu = dict(menu)
        safe_menu["items"] = []
        safe_result["menu"] = safe_menu
        return safe_result, [
            "Menu items were unavailable. No dishes were exposed."
    ]

    safe_items: list[dict[str, Any]] = []
    removed_diet = 0
    removed_allergen = 0
    removed_unknown = 0

    for dish in items:
        if not isinstance(dish, dict):
            continue

        conflict, reason = _dish_conflicts_with_profile(
            dish=dish,
            diet=diet,
            user_allergens=user_allergens,
        )

        if conflict:
            if reason == "diet":
                removed_diet += 1
            elif reason == "allergen":
                removed_allergen += 1
            elif reason == "unknown_allergen_metadata":
                removed_unknown += 1
            continue

        safe_items.append(dish)

    filtered_result = dict(result)
    filtered_menu = dict(menu)
    filtered_menu["items"] = safe_items
    filtered_result["menu"] = filtered_menu

    warnings: list[str] = []

    if removed_diet:
        warnings.append(
            f"{removed_diet} dish(es) were hidden because they conflict with your saved diet."
        )

    if removed_allergen:
        warnings.append(
            f"{removed_allergen} dish(es) were hidden because their listed allergens conflict with your profile."
        )

    if removed_unknown:
        warnings.append(
            f"{removed_unknown} dish(es) were hidden because allergen metadata was missing or empty."
        )

    if not safe_items:
        warnings.append(
            "No dishes passed the available dietary and allergen checks. "
            "Do not recommend an unverified dish."
        )

    return filtered_result, warnings


def _summarize_result(
    tool_name: str,
    result: dict[str, Any],
) -> tuple[str, str]:
    """Return (status, short human-readable summary) without leaking secrets."""
    if isinstance(result.get("error"), dict):
        err = result["error"]
        code = str(err.get("code") or "ERROR")
        msg = str(err.get("message") or "Tool call failed.")
        return "error", f"{code}: {msg}"

    if tool_name == "search_restaurants":
        return "success", f"Found {result.get('total', 0)} restaurant(s)."

    if tool_name == "get_menu":
        items = _get_menu_items(result)
        name = (result.get("restaurant") or {}).get("name") or "restaurant"
        return "success", f"Loaded {len(items)} safe dish(es) from {name}."

    if tool_name in ("add_to_cart", "view_cart"):
        return (
            "success",
            f"Cart has {result.get('item_count', 0)} item(s) "
            f"(₹{result.get('item_subtotal_inr', 0)}).",
        )

    if tool_name == "preview_order":
        return (
            "success",
            f"Preview ready: total ₹{result.get('total_inr', 0)}. "
            "Awaiting explicit confirmation.",
        )

    if tool_name == "place_order":
        return (
            "success",
            f"Order {result.get('id', '')} placed "
            f"({result.get('status', 'PLACED')}).",
        )

    if tool_name == "track_order":
        return "success", f"Order status: {result.get('status', 'UNKNOWN')}."

    if tool_name == "cancel_order":
        return "success", f"Order cancelled ({result.get('status', 'CANCELLED')})."

    return "success", "Completed."


class GenieAgentOrchestrator:
    """Coordinates Gemini reasoning with the real remote MCP server."""

    def __init__(
        self,
        mcp_client: MCPClientManager | None = None,
        gemini_client: GeminiClient | None = None,
        session_store: SessionStore | None = None,
    ) -> None:
        self.mcp = mcp_client or MCPClientManager()
        self.gemini = gemini_client or GeminiClient()
        self.sessions = session_store or SessionStore()

    async def handle_chat(
        self,
        *,
        user_id: str,
        bearer_token: str,
        message: str,
        session_id: str | None = None,
    ) -> ChatResponse:
        """Process one user turn with a bounded MCP tool-calling loop."""
        session, ownership_error = self.sessions.get_or_create_session(
            session_id,
            user_id,
        )

        if ownership_error:
            raise PermissionError(
                "Session does not belong to the authenticated user."
            )

        settings = get_settings()

        tools: list[DiscoveredTool] = await self.mcp.list_tools(bearer_token)

        self.sessions.append_message(session, "user", message)

        if not self.gemini.is_configured:
            reply = (
                "Gemini is not configured on this server (GEMINI_API_KEY is missing). "
                "You can still browse restaurants, view menus, manage your cart, preview, "
                "and place orders using the controls below."
            )
            self.sessions.append_message(session, "model", reply)

            return ChatResponse(
                session_id=session.session_id,
                reply=reply,
                warnings=[
                    "GEMINI_API_KEY is not set; natural-language chat is unavailable."
                ],
            )

        # Load saved dietary restrictions before Gemini receives any menu data.
        profile = await _fetch_user_profile(
            bearer_token=bearer_token,
            commerce_api_base_url=settings.commerce_api_base_url,
        )

        profile_available = profile is not None

        profile_warning: list[str] = []

        if not profile_available:
            profile_warning.append(
                "Your saved dietary profile could not be verified. "
                "Menu recommendations will be blocked until your profile is available."
            )

        contents: list[dict[str, Any]] = [
            {
                "role": m["role"],
                "parts": [{"text": m["content"]}],
            }
            for m in session.messages
        ]

        if profile_available and profile and contents:
            diet_val, allergen_set = _get_profile_constraints(profile)
            city_val = str(profile.get("city") or "").strip() or "unknown"
            budget_val = profile.get("default_budget")
            allergen_str = ", ".join(sorted(allergen_set)) if allergen_set else "none"
            budget_str = f"₹{budget_val}" if budget_val is not None else "not set"
            profile_note = (
                f"[Customer profile — city: {city_val}, diet: {diet_val or 'not set'}, "
                f"allergens: {allergen_str}, default_budget: {budget_str}. "
                f"Always search restaurants in {city_val} and filter menus accordingly.]\n\n"
            )
            for entry in contents:
                if entry.get("role") == "user" and entry.get("parts"):
                    first_text = entry["parts"][0].get("text", "")
                    entry["parts"] = [{"text": profile_note + first_text}]
                    break

        tool_activity: list[ToolActivity] = []
        latest_cart: dict[str, Any] | None = None
        pending_preview: dict[str, Any] | None = None
        warnings: list[str] = list(profile_warning)
        final_reply = ""
        pinned_model: str | None = None

        for round_idx in range(settings.agent_max_tool_rounds):
            try:
                if round_idx == 0:
                    turn = self.gemini.generate(contents, tools)
                    pinned_model = getattr(turn, "model_used", None) or None
                else:
                    try:
                        turn = self.gemini.generate(
                            contents,
                            tools,
                            model_name=pinned_model,
                            allow_failover=False,
                        )
                    except TypeError:
                        turn = self.gemini.generate(contents, tools)

            except Exception as exc:
                print(
                    f"Gemini generation error: {type(exc).__name__}: {exc}",
                    flush=True,
                )
                final_reply = (
                    f"I encountered an error talking to Gemini "
                    f"({type(exc).__name__}). Please try again."
                )
                warnings.append("Gemini generation failed.")
                break

            if not turn.function_calls:
                final_reply = turn.text or "How else can I help with your order?"
                break

            if turn.original_content is not None:
                contents.append(turn.original_content)
            else:
                model_parts: list[dict[str, Any]] = []

                if turn.text:
                    model_parts.append({"text": turn.text})

                for name, args in turn.function_calls:
                    model_parts.append(
                        {
                            "function_call": {
                                "name": name,
                                "args": args,
                            }
                        }
                    )

                contents.append(
                    {
                        "role": "model",
                        "parts": model_parts,
                    }
                )

            response_parts: list[dict[str, Any]] = []

            for name, args in turn.function_calls:
                # Free-form chat must never place an order.
                if name == "place_order":
                    blocked_payload = {
                        "error": {
                            "code": "EXPLICIT_CONFIRMATION_REQUIRED",
                            "message": (
                                "Order placement is blocked from chat. "
                                "Call preview_order first and ask the user "
                                "to click 'Confirm and place order'."
                            ),
                        }
                    }

                    tool_activity.append(
                        ToolActivity(
                            tool_name=name,
                            arguments={},
                            status="blocked",
                            summary=(
                                "Blocked: requires explicit UI confirmation button."
                            ),
                        )
                    )

                    response_parts.append(
                        {
                            "function_response": {
                                "name": name,
                                "response": blocked_payload,
                            }
                        }
                    )
                    continue

                if name not in EXPECTED_TOOLS:
                    unknown_payload = {
                        "error": {
                            "code": "UNKNOWN_TOOL",
                            "message": f"Tool '{name}' is not recognized.",
                        }
                    }

                    tool_activity.append(
                        ToolActivity(
                            tool_name=name,
                            arguments={},
                            status="blocked",
                            summary=f"Blocked unknown tool '{name}'.",
                        )
                    )

                    response_parts.append(
                        {
                            "function_response": {
                                "name": name,
                                "response": unknown_payload,
                            }
                        }
                    )
                    continue

                # Fail closed: do not expose menus to Gemini if profile
                # restrictions cannot be retrieved and verified.
                if name == "get_menu" and not profile_available:
                    blocked_payload = {
                        "error": {
                            "code": "PROFILE_UNAVAILABLE",
                            "message": (
                                "The saved dietary profile could not be verified. "
                                "Menu recommendations are temporarily blocked."
                            ),
                        }
                    }

                    tool_activity.append(
                        ToolActivity(
                            tool_name=name,
                            arguments={},
                            status="blocked",
                            summary="Blocked menu access because profile verification failed.",
                        )
                    )

                    response_parts.append(
                        {
                            "function_response": {
                                "name": name,
                                "response": blocked_payload,
                            }
                        }
                    )
                    continue

                try:
                    raw_result = await self.mcp.call_tool(
                        bearer_token,
                        name,
                        args,
                    )
                except MCPClientError as exc:
                    raw_result = {
                        "error": {
                            "code": exc.code,
                            "message": exc.message,
                        }
                    }
                safe_result = raw_result
                if name == "get_menu" and "error" not in raw_result:
                    safe_result, filter_warnings = _filter_menu_for_profile(
                        raw_result,
                        profile or {},
                    )
                    warnings.extend(filter_warnings)

                elif name == "preview_order" and "error" not in raw_result:
                    safe_result = self.sessions.store_pending_preview(
                        session,
                        raw_result,
                    )
                    pending_preview = safe_result

                    if isinstance(safe_result.get("warnings"), list):
                        warnings.extend(
                            str(w) for w in safe_result["warnings"]
                        )

                elif name in ("add_to_cart", "view_cart") and "error" not in raw_result:
                    latest_cart = raw_result

                    if isinstance(raw_result.get("warnings"), list):
                        warnings.extend(
                            str(w) for w in raw_result["warnings"]
                        )

                status_str, summary = _summarize_result(
                    name,
                    safe_result,
                )

                safe_args = {
                    key: value
                    for key, value in args.items()
                    if key != "confirmation_token"
                }

                tool_activity.append(
                    ToolActivity(
                        tool_name=name,
                        arguments=safe_args,
                        status=(
                            "error" if status_str == "error" else "success"
                        ),
                        summary=summary,
                    )
                )

                response_parts.append(
                    {
                        "function_response": {
                            "name": name,
                            "response": safe_result,
                        }
                    }
                )

            contents.append(
                {
                    "role": "user",
                    "parts": response_parts,
                }
            )

        else:
            final_reply = (
                "I reached the maximum number of tool calls for this request. "
                "Please narrow your request and try again."
            )
            warnings.append("Agent tool loop limit reached.")

        self.sessions.append_message(
            session,
            "model",
            final_reply,
        )

        dedup_warnings = list(dict.fromkeys(warnings))

        return ChatResponse(
            session_id=session.session_id,
            reply=final_reply,
            tool_activity=tool_activity,
            cart=latest_cart,
            pending_preview=pending_preview,
            warnings=dedup_warnings,
        )

    async def confirm_order(
        self,
        *,
        user_id: str,
        bearer_token: str,
        session_id: str,
        preview_id: str,
        budget_approved: bool = False,
        high_value_approved: bool = False,
    ) -> dict[str, Any]:
        """Execute MCP place_order ONLY for an explicit, valid server-side preview."""
        pending = self.sessions.get_pending_preview(
            user_id,
            session_id,
            preview_id,
        )

        if pending is None:
            return {
                "error": {
                    "code": "CONFIRMATION_REQUIRED",
                    "message": (
                        "Preview not found or does not belong to this session. "
                        "Please preview again."
                    ),
                    "status_code": 404,
                    "details": {},
                }
            }

        if pending.consumed:
            return {
                "error": {
                    "code": "CONFIRMATION_REPLAYED",
                    "message": "This preview has already been confirmed.",
                    "status_code": 409,
                    "details": {},
                }
            }

        if (
            pending.expires_at is not None
            and pending.expires_at <= datetime.now(timezone.utc)
        ):
            return {
                "error": {
                    "code": "CONFIRMATION_EXPIRED",
                    "message": (
                        "This preview has expired. Please preview your order again."
                    ),
                    "status_code": 409,
                    "details": {},
                }
            }

        result = await self.mcp.call_tool(
            bearer_token,
            "place_order",
            {
                "confirmation_token": pending.confirmation_token,
                "budget_approved": budget_approved,
                "high_value_approved": high_value_approved,
            },
        )

        if "error" not in result:
            self.sessions.mark_preview_consumed(pending)

        return result

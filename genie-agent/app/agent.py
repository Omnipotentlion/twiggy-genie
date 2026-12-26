"""Bounded tool-calling orchestrator enforcing MCP-only access and confirmation safety."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.gemini import GeminiClient
from app.mcp_client import DiscoveredTool, EXPECTED_TOOLS, MCPClientError, MCPClientManager
from app.schemas import ChatResponse, ToolActivity
from app.sessions import ConversationSession, SessionStore


def _summarize_result(tool_name: str, result: dict[str, Any]) -> tuple[str, str]:
    """Return (status, short human-readable summary) without leaking secrets."""
    if isinstance(result.get("error"), dict):
        err = result["error"]
        code = str(err.get("code") or "ERROR")
        msg = str(err.get("message") or "Tool call failed.")
        return "error", f"{code}: {msg}"
    if tool_name == "search_restaurants":
        return "success", f"Found {result.get('total', 0)} restaurant(s)."
    if tool_name == "get_menu":
        items = (result.get("menu") or {}).get("items") or []
        name = (result.get("restaurant") or {}).get("name") or "restaurant"
        return "success", f"Loaded {len(items)} dish(es) from {name}."
    if tool_name in ("add_to_cart", "view_cart"):
        return "success", f"Cart has {result.get('item_count', 0)} item(s) (₹{result.get('item_subtotal_inr', 0)})."
    if tool_name == "preview_order":
        return "success", f"Preview ready: total ₹{result.get('total_inr', 0)}. Awaiting explicit confirmation."
    if tool_name == "place_order":
        return "success", f"Order {result.get('id', '')} placed ({result.get('status', 'PLACED')})."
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
        session, ownership_error = self.sessions.get_or_create_session(session_id, user_id)
        if ownership_error:
            raise PermissionError("Session does not belong to the authenticated user.")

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
                warnings=["GEMINI_API_KEY is not set; natural-language chat is unavailable."],
            )

        contents: list[dict[str, Any]] = [
            {"role": m["role"], "parts": [{"text": m["content"]}]}
            for m in session.messages
        ]

        tool_activity: list[ToolActivity] = []
        latest_cart: dict[str, Any] | None = None
        pending_preview: dict[str, Any] | None = None
        warnings: list[str] = []
        final_reply = ""
        pinned_model: str | None = None

        for round_idx in range(settings.agent_max_tool_rounds):
            try:
                if round_idx == 0:
                    turn = self.gemini.generate(contents, tools)
                    pinned_model = getattr(turn, "model_used", None) or None
                else:
                    # Keep the same model pinned for the entire multi-step tool turn.
                    try:
                        turn = self.gemini.generate(
                            contents,
                            tools,
                            model_name=pinned_model,
                            allow_failover=False,
                        )
                    except TypeError:
                        # Compatibility for minimal test doubles with (contents, tools) signature.
                        turn = self.gemini.generate(contents, tools)
            except Exception as exc:
                print(
                    f"Gemini generation error: {type(exc).__name__}: {exc}",
                    flush=True,
                )
                final_reply = f"I encountered an error talking to Gemini ({type(exc).__name__}). Please try again."
                warnings.append("Gemini generation failed.")
                break

            if not turn.function_calls:
                final_reply = turn.text or "How else can I help with your order?"
                break

            if turn.original_content is not None:
                # Preserve Gemini's original Content, including thought signatures.
                contents.append(turn.original_content)
            else:
                # Backward-compatible fallback for mocked/test model turns.
                model_parts: list[dict[str, Any]] = []
                if turn.text:
                    model_parts.append({"text": turn.text})
                for name, args in turn.function_calls:
                    model_parts.append(
                        {"function_call": {"name": name, "args": args}}
                    )
                contents.append({"role": "model", "parts": model_parts})

            response_parts: list[dict[str, Any]] = []
            for name, args in turn.function_calls:
                # Hard safety block: place_order may NEVER be triggered by free-form chat.
                if name == "place_order":
                    blocked_payload = {
                        "error": {
                            "code": "EXPLICIT_CONFIRMATION_REQUIRED",
                            "message": (
                                "Order placement is blocked from chat. Call preview_order first and "
                                "ask the user to click 'Confirm and place order'."
                            ),
                        }
                    }
                    tool_activity.append(
                        ToolActivity(
                            tool_name=name,
                            arguments={},
                            status="blocked",
                            summary="Blocked: requires explicit UI confirmation button.",
                        )
                    )
                    response_parts.append(
                        {"function_response": {"name": name, "response": blocked_payload}}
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
                        {"function_response": {"name": name, "response": unknown_payload}}
                    )
                    continue

                try:
                    raw_result = await self.mcp.call_tool(bearer_token, name, args)
                except MCPClientError as exc:
                    raw_result = {"error": {"code": exc.code, "message": exc.message}}

                safe_result = raw_result
                if name == "preview_order" and "error" not in raw_result:
                    safe_result = self.sessions.store_pending_preview(session, raw_result)
                    pending_preview = safe_result
                    if isinstance(safe_result.get("warnings"), list):
                        warnings.extend(str(w) for w in safe_result["warnings"])
                elif name in ("add_to_cart", "view_cart") and "error" not in raw_result:
                    latest_cart = raw_result
                    if isinstance(raw_result.get("warnings"), list):
                        warnings.extend(str(w) for w in raw_result["warnings"])

                status_str, summary = _summarize_result(name, safe_result)
                safe_args = {k: v for k, v in args.items() if k != "confirmation_token"}
                tool_activity.append(
                    ToolActivity(
                        tool_name=name,
                        arguments=safe_args,
                        status="error" if status_str == "error" else "success",
                        summary=summary,
                    )
                )
                response_parts.append(
                    {"function_response": {"name": name, "response": safe_result}}
                )

            contents.append({"role": "user", "parts": response_parts})
        else:
            final_reply = (
                "I reached the maximum number of tool calls for this request. "
                "Please narrow your request and try again."
            )
            warnings.append("Agent tool loop limit reached.")

        self.sessions.append_message(session, "model", final_reply)
        # Deduplicate warnings preserving order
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
        pending = self.sessions.get_pending_preview(user_id, session_id, preview_id)
        if pending is None:
            return {
                "error": {
                    "code": "CONFIRMATION_REQUIRED",
                    "message": "Preview not found or does not belong to this session. Please preview again.",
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
        if pending.expires_at is not None and pending.expires_at <= datetime.now(timezone.utc):
            return {
                "error": {
                    "code": "CONFIRMATION_EXPIRED",
                    "message": "This preview has expired. Please preview your order again.",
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

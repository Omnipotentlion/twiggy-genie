"""Official MCP Python SDK Streamable HTTP client wrapper (mcp==2.4.1)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import get_settings

EXPECTED_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


class MCPClientError(Exception):
    """Raised when connecting to or invoking a tool on the remote MCP server fails."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class DiscoveredTool:
    """Tool metadata discovered dynamically from the MCP server."""

    name: str
    description: str
    input_schema: dict[str, Any]


def _extract_tool_json(result: Any) -> dict[str, Any]:
    """Extract structured JSON dict from an MCP CallToolResult."""
    if getattr(result, "isError", False):
        msg = "MCP tool execution failed."
        if getattr(result, "content", None):
            text = getattr(result.content[0], "text", "")
            if text:
                msg = text
        return {"error": {"code": "TOOL_ERROR", "message": msg, "details": {}}}

    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        if "result" in structured and len(structured) == 1 and isinstance(structured["result"], dict):
            return structured["result"]
        return structured

    content = getattr(result, "content", None) or []
    if content:
        text = getattr(content[0], "text", "")
        if text:
            try:
                parsed = json.loads(text)
                return parsed if isinstance(parsed, dict) else {"data": parsed}
            except ValueError:
                return {"text": text}
    return {}


class MCPClientManager:
    """Connects to the remote MCP server using the official Streamable HTTP client.

    Every request opens a fresh authenticated HTTP client carrying only the
    current user's Bearer token — never sharing auth headers across users.
    """

    def __init__(
        self,
        mcp_server_url: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        self.mcp_server_url = mcp_server_url or settings.mcp_server_url
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else settings.mcp_timeout_seconds
        )

    async def list_tools(self, bearer_token: str) -> list[DiscoveredTool]:
        """Discover all available tools from the remote MCP server."""
        try:
            async with httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {bearer_token}"},
                timeout=self.timeout_seconds,
            ) as http_client:
                async with streamable_http_client(
                    self.mcp_server_url, http_client=http_client
                ) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        listed = await session.list_tools()
                        return [
                            DiscoveredTool(
                                name=t.name,
                                description=t.description or "",
                                input_schema=t.input_schema or {"type": "object", "properties": {}},
                            )
                            for t in listed.tools
                        ]
        except Exception as exc:
            import traceback

            print("========== MCP CONNECTION FAILURE ==========", flush=True)
            traceback.print_exception(
                type(exc),
                exc,
                exc.__traceback__,
            )

            if isinstance(exc, BaseExceptionGroup):
                for index, nested in enumerate(exc.exceptions, start=1):
                    print(
                        f"========== NESTED EXCEPTION {index} ==========",
                        flush=True,
                    )
                    traceback.print_exception(
                        type(nested),
                        nested,
                        nested.__traceback__,
                    )

            print("=============================================", flush=True)

            raise MCPClientError(
                "MCP_CONNECTION_ERROR",
                f"Failed to connect to MCP server: {type(exc).__name__}",
            ) from exc

    async def call_tool(
        self,
        bearer_token: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a single tool on the remote MCP server using the user's Bearer token."""
        if tool_name not in EXPECTED_TOOLS:
            raise MCPClientError("UNKNOWN_TOOL", f"Tool '{tool_name}' is not allowed.")

        # Strip any model-supplied user_id defensively (identity comes strictly from JWT).
        clean_args = {
            k: v for k, v in (arguments or {}).items() if k != "user_id" and v is not None
        }

        try:
            async with httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {bearer_token}"},
                timeout=self.timeout_seconds,
            ) as http_client:
                async with streamable_http_client(
                    self.mcp_server_url, http_client=http_client
                ) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool(tool_name, clean_args)
                        return _extract_tool_json(result)
        except MCPClientError:
            raise
        except Exception as exc:
            raise MCPClientError(
                "MCP_TOOL_ERROR",
                f"MCP tool '{tool_name}' failed: {type(exc).__name__}",
            ) from exc

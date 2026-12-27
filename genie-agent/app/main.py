"""FastAPI entrypoint for the Twiggy Genie Agent backend (S5)."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent import GenieAgentOrchestrator
from app.auth import AuthenticatedPrincipal, get_current_principal
from app.config import get_settings
from app.mcp_client import MCPClientError
from app.schemas import (
    AddCartItemProxyRequest,
    CancelOrderProxyRequest,
    ChatRequest,
    ChatResponse,
    ConfirmOrderRequest,
    EvalTokenProxyRequest,
    EvalTokenProxyResponse,
    LoginProxyRequest,
    OperatorStatusUpdateProxyRequest,
    ProfileUpdateProxyRequest,
    SignupProxyRequest,
    UpdateCartItemProxyRequest,
)

settings = get_settings()
app = FastAPI(
    title="Twiggy Genie Agent Backend",
    version="0.1.0-s5",
    description="Gemini-powered ordering agent using the official MCP Streamable HTTP client.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Operator-Key"],
)

orchestrator = GenieAgentOrchestrator()


def _mcp_result_response(result: dict[str, Any], success_status: int = 200) -> JSONResponse:
    if isinstance(result.get("error"), dict):
        err = result["error"]
        code = int(err.get("status_code") or 400)
        return JSONResponse(status_code=code, content={"error": err})
    return JSONResponse(status_code=success_status, content=result)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "twiggy-genie-agent",
        "gemini_configured": orchestrator.gemini.is_configured,
        "mcp_server_url": settings.mcp_server_url,
    }


async def _proxy_commerce(
    method: str,
    path: str,
    *,
    bearer_token: str | None = None,
    json_body: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    url = f"{settings.commerce_api_base_url.rstrip('/')}{path}"
    headers: dict[str, str] = {"Accept": "application/json"}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    if extra_headers:
        headers.update(extra_headers)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.request(method, url, headers=headers, json=json_body)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "UPSTREAM_UNAVAILABLE",
                "message": "Unable to reach Commerce API.",
            },
        ) from exc
    data = resp.json() if resp.content else {}
    return JSONResponse(status_code=resp.status_code, content=data)


@app.post("/api/agent/eval-token", response_model=EvalTokenProxyResponse)
async def create_eval_token(payload: EvalTokenProxyRequest) -> EvalTokenProxyResponse:
    """Bootstrap an evaluation session via Commerce API POST /api/eval/token."""
    url = f"{settings.commerce_api_base_url.rstrip('/')}/api/eval/token"
    body = payload.model_dump(exclude_none=True)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, json=body)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "UPSTREAM_UNAVAILABLE", "message": "Unable to reach Commerce API."},
        ) from exc
    if not resp.is_success:
        return JSONResponse(status_code=resp.status_code, content=resp.json())  # type: ignore[return-value]
    return EvalTokenProxyResponse(**resp.json())


@app.post("/api/agent/auth/signup")
async def auth_signup(payload: SignupProxyRequest) -> JSONResponse:
    """Register a customer account via Commerce API."""
    return await _proxy_commerce(
        "POST",
        "/api/auth/signup",
        json_body=payload.model_dump(exclude_none=True),
    )


@app.post("/api/agent/auth/login")
async def auth_login(payload: LoginProxyRequest) -> JSONResponse:
    """Authenticate an existing customer via Commerce API."""
    return await _proxy_commerce(
        "POST",
        "/api/auth/login",
        json_body=payload.model_dump(),
    )


@app.post("/api/agent/auth/logout")
async def auth_logout(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    """Revoke the customer bearer token in Commerce API and clear local agent sessions."""
    orchestrator.sessions.revoke_user_sessions(principal.user_id)
    return await _proxy_commerce(
        "POST",
        "/api/auth/logout",
        bearer_token=principal.bearer_token,
    )


@app.get("/api/agent/me")
async def get_profile(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "GET",
        "/api/me",
        bearer_token=principal.bearer_token,
    )


@app.patch("/api/agent/me")
async def update_profile(
    payload: ProfileUpdateProxyRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "PATCH",
        "/api/me",
        bearer_token=principal.bearer_token,
        json_body=payload.model_dump(exclude_unset=True),
    )


@app.get("/api/agent/tools")
async def list_tools(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Return tools dynamically discovered from the remote MCP server."""
    try:
        tools = await orchestrator.mcp.list_tools(principal.bearer_token)
    except MCPClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return {
        "tools": [
            {"name": t.name, "description": t.description}
            for t in tools
        ]
    }


@app.post("/api/agent/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> ChatResponse:
    """Handle one conversational turn via Gemini + official MCP client."""
    try:
        return await orchestrator.handle_chat(
            user_id=principal.user_id,
            bearer_token=principal.bearer_token,
            message=payload.message,
            session_id=payload.session_id,
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": str(exc)},
        ) from exc
    except MCPClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@app.get("/api/agent/restaurants")
async def search_restaurants(
    city: str | None = Query(default=None),
    search: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    open_only: bool | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_rating: float | None = Query(default=None, ge=0, le=5),
    price_band: int | None = Query(default=None, ge=1, le=4),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    result = await orchestrator.mcp.call_tool(
        principal.bearer_token,
        "search_restaurants",
        {
            "city": city,
            "search": search,
            "cuisine": cuisine,
            "open_only": open_only,
            "min_rating": min_rating,
            "max_rating": max_rating,
            "price_band": price_band,
            "page": page,
            "page_size": page_size,
        },
    )
    return _mcp_result_response(result)


@app.get("/api/agent/menu/{restaurant_id}")
async def get_menu(
    restaurant_id: str,
    veg_type: str | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergen: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=50),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    result = await orchestrator.mcp.call_tool(
        principal.bearer_token,
        "get_menu",
        {
            "restaurant_id": restaurant_id,
            "veg_type": veg_type,
            "jain_friendly": jain_friendly,
            "exclude_allergen": exclude_allergen,
            "search": search,
            "page": page,
            "page_size": page_size,
        },
    )
    return _mcp_result_response(result)


@app.get("/api/agent/cart")
async def view_cart(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    result = await orchestrator.mcp.call_tool(principal.bearer_token, "view_cart", {})
    return _mcp_result_response(result)


@app.post("/api/agent/cart/items")
async def add_cart_item(
    payload: AddCartItemProxyRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    result = await orchestrator.mcp.call_tool(
        principal.bearer_token,
        "add_to_cart",
        payload.model_dump(exclude_none=True),
    )
    return _mcp_result_response(result)


@app.patch("/api/agent/cart/items/{item_id}")
async def update_cart_item_quantity(
    item_id: str,
    payload: UpdateCartItemProxyRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "PATCH",
        f"/api/cart/items/{item_id}",
        bearer_token=principal.bearer_token,
        json_body=payload.model_dump(),
    )


@app.delete("/api/agent/cart/items/{item_id}")
async def remove_cart_item(
    item_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "DELETE",
        f"/api/cart/items/{item_id}",
        bearer_token=principal.bearer_token,
    )


@app.delete("/api/agent/cart")
async def clear_cart(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "DELETE",
        "/api/cart",
        bearer_token=principal.bearer_token,
    )


@app.get("/api/agent/orders")
async def list_orders(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    return await _proxy_commerce(
        "GET",
        "/api/orders",
        bearer_token=principal.bearer_token,
    )


@app.post("/api/agent/operator/orders/{order_id}/status")
async def operator_transition_order(
    order_id: str,
    payload: OperatorStatusUpdateProxyRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    x_operator_key: str | None = Header(default=None, alias="X-Operator-Key"),
) -> JSONResponse:
    """Advance an order lifecycle status via authenticated operator endpoint.

    Never exposes OPERATOR_API_KEY to the browser. In non-production demo mode,
    verifies the caller owns the order before using the server-side demo key.
    """
    if x_operator_key and x_operator_key.strip():
        op_key = x_operator_key.strip()
    elif settings.app_env.lower() != "production":
        ownership_check = await _proxy_commerce(
            "GET",
            f"/api/orders/{order_id}",
            bearer_token=principal.bearer_token,
        )
        if ownership_check.status_code != 200:
            return ownership_check
        op_key = settings.operator_api_key
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FORBIDDEN",
                "message": "Explicit operator credentials are required in production.",
            },
        )

    return await _proxy_commerce(
        "POST",
        f"/api/operator/orders/{order_id}/status",
        json_body=payload.model_dump(exclude_none=True),
        extra_headers={"X-Operator-Key": op_key},
    )


@app.post("/api/agent/preview-order")
async def preview_order(
    session_id: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    """Call MCP preview_order and hold confirmation_token strictly server-side."""
    session, ownership_error = orchestrator.sessions.get_or_create_session(
        session_id, principal.user_id
    )
    if ownership_error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Session does not belong to you."},
        )
    result = await orchestrator.mcp.call_tool(principal.bearer_token, "preview_order", {})
    if "error" in result:
        return _mcp_result_response(result)
    sanitized = orchestrator.sessions.store_pending_preview(session, result)
    sanitized["session_id"] = session.session_id
    return JSONResponse(status_code=200, content=sanitized)


@app.post("/api/agent/confirm-order")
async def confirm_order(
    payload: ConfirmOrderRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    """Explicit UI confirmation endpoint calling MCP place_order once."""
    result = await orchestrator.confirm_order(
        user_id=principal.user_id,
        bearer_token=principal.bearer_token,
        session_id=payload.session_id,
        preview_id=payload.preview_id,
        budget_approved=payload.budget_approved,
        high_value_approved=payload.high_value_approved,
    )
    return _mcp_result_response(result, success_status=201)


@app.get("/api/agent/orders/{order_id}")
async def track_order(
    order_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    result = await orchestrator.mcp.call_tool(
        principal.bearer_token, "track_order", {"order_id": order_id}
    )
    return _mcp_result_response(result)


@app.post("/api/agent/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    payload: CancelOrderProxyRequest | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> JSONResponse:
    args: dict[str, Any] = {"order_id": order_id}
    if payload is not None and payload.reason is not None:
        args["reason"] = payload.reason
    result = await orchestrator.mcp.call_tool(principal.bearer_token, "cancel_order", args)
    return _mcp_result_response(result)

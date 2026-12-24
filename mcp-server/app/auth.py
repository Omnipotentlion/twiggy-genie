"""Bearer JWT authentication and per-request principal context for MCP."""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

import jwt
from jwt import InvalidTokenError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import get_settings


class MCPAuthError(Exception):
    """Raised when an incoming MCP request lacks a valid Bearer JWT."""


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Validated user identity derived solely from the Bearer JWT."""

    user_id: str
    is_eval: bool
    bearer_token: str


_current_principal: ContextVar[AuthenticatedPrincipal | None] = ContextVar(
    "twiggy_mcp_current_principal",
    default=None,
)


def set_current_principal(
    principal: AuthenticatedPrincipal,
) -> Token[AuthenticatedPrincipal | None]:
    return _current_principal.set(principal)


def reset_current_principal(token: Token[AuthenticatedPrincipal | None]) -> None:
    _current_principal.reset(token)


def get_current_principal() -> AuthenticatedPrincipal:
    """Return the authenticated principal for the active MCP request."""
    principal = _current_principal.get()
    if principal is None:
        raise MCPAuthError("Authentication required.")
    return principal


def validate_bearer_token(token: str) -> AuthenticatedPrincipal:
    """Validate HS256 JWT signature, expiry, type, and UUID subject."""
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except InvalidTokenError as exc:
        raise MCPAuthError("Invalid or expired access token.") from exc

    if payload.get("type") != "access":
        raise MCPAuthError("Invalid token type.")

    try:
        normalized_sub = str(uuid.UUID(str(payload["sub"])))
    except ValueError as exc:
        raise MCPAuthError("Invalid token subject.") from exc

    return AuthenticatedPrincipal(
        user_id=normalized_sub,
        is_eval=bool(payload.get("is_eval", False)),
        bearer_token=token,
    )


def _extract_bearer_token(authorization_header: str | None) -> str:
    if not authorization_header:
        raise MCPAuthError("Authentication required.")
    parts = authorization_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise MCPAuthError("Invalid authorization header format.")
    return parts[1].strip()


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Enforce Bearer JWT validation on every request to the MCP endpoint.

    Never logs bearer tokens or signing secrets.
    """

    def __init__(self, app: Any, protected_prefix: str = "/mcp") -> None:
        super().__init__(app)
        self.protected_prefix = protected_prefix.rstrip("/") or "/mcp"

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        path = request.url.path
        if path != self.protected_prefix and not path.startswith(self.protected_prefix + "/"):
            return await call_next(request)

        try:
            raw_token = _extract_bearer_token(request.headers.get("authorization"))
            principal = validate_bearer_token(raw_token)
        except MCPAuthError as exc:
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "AUTH_REQUIRED",
                        "message": str(exc),
                        "details": {},
                    }
                },
                headers={"WWW-Authenticate": "Bearer"},
            )

        ctx_token = set_current_principal(principal)
        try:
            return await call_next(request)
        finally:
            reset_current_principal(ctx_token)

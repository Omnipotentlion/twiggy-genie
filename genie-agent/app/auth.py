"""Bearer JWT authentication matching Commerce API and MCP server."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi import Depends
from jwt import InvalidTokenError

from app.config import get_settings

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Validated user identity derived solely from the Bearer JWT."""

    user_id: str
    is_eval: bool
    bearer_token: str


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
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Invalid or expired access token."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Invalid token type."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        normalized_sub = str(uuid.UUID(str(payload["sub"])))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Invalid token subject."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AuthenticatedPrincipal(
        user_id=normalized_sub,
        is_eval=bool(payload.get("is_eval", False)),
        bearer_token=token,
    )


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedPrincipal:
    """FastAPI dependency resolving the authenticated principal from Bearer token."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Authentication required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    return validate_bearer_token(credentials.credentials.strip())

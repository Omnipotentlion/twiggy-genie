"""Reusable FastAPI authentication and operator authorization dependencies."""

from __future__ import annotations

import hmac
import uuid

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import TokenValidationError, decode_access_token
from app.models.user import RevokedToken, User
from app.repositories.user import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)


def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str:
    """Extract and require a raw Bearer token string from Authorization header."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


def get_current_user(
    token: str = Depends(get_bearer_token),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and return the authenticated User from an active, unrevoked Bearer token.

    Shared by both registered users and evaluation users. Never accepts or
    trusts a user ID supplied outside the validated credential.
    """
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (TokenValidationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    jti = payload.get("jti")
    if isinstance(jti, str) and jti:
        revoked = db.scalar(select(RevokedToken.jti).where(RevokedToken.jti == jti))
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been logged out.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    user = UserRepository.get_by_id(db, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def require_operator(
    x_operator_key: str | None = Header(default=None, alias="X-Operator-Key"),
) -> str:
    """Verify server-configured operator key for privileged order lifecycle transitions."""
    if not x_operator_key or not x_operator_key.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Operator credentials required.",
        )

    expected = get_settings().operator_api_key.encode("utf-8")
    provided = x_operator_key.strip().encode("utf-8")
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid operator credentials.",
        )

    return "operator"

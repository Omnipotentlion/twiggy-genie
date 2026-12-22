"""Authentication REST router (S2.2: signup and login)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas.auth import AuthTokenResponse, LoginRequest, SignupRequest
from app.services.auth import AuthService

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def signup(
    payload: SignupRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Register a user, hash password, persist allergens, and issue a bearer token."""
    return AuthService.signup(db, payload)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue a bearer token",
)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify normalized email + password and return a signed bearer token."""
    return AuthService.login(db, payload)

"""Authentication service layer for registration, login, and user mapping."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.auth import (
    AuthTokenResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    SignupRequest,
    UserPublic,
)


def to_user_public(user: User) -> UserPublic:
    """Map ORM User to public schema without sensitive fields."""
    return UserPublic(
        id=user.id,
        email=user.email,
        is_eval=user.is_eval,
        city=user.city,
        delivery_address=user.delivery_address,
        lat=user.lat,
        lng=user.lng,
        diet=user.diet,  # type: ignore[arg-type]
        default_budget=user.default_budget,
        allergens=sorted(ua.allergen for ua in user.allergens),
    )


class AuthService:
    """Handles user signup, login, and bearer token issuance."""

    @staticmethod
    def signup(db: Session, payload: SignupRequest) -> AuthTokenResponse:
        existing = UserRepository.get_by_email(db, payload.email)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        pw_hash = hash_password(payload.password)
        try:
            user = UserRepository.create_user(
                db,
                email=payload.email,
                password_hash=pw_hash,
                is_eval=False,
                city=payload.city,
                diet=payload.diet,
                allergens=list(payload.allergens),
                delivery_address=payload.delivery_address,
                lat=payload.lat,
                lng=payload.lng,
                default_budget=payload.default_budget,
            )
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from exc

        token, expires_in = create_access_token(user.id, is_eval=user.is_eval)
        return AuthTokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=to_user_public(user),
        )

    @staticmethod
    def issue_eval_token(db: Session, payload: EvalTokenRequest) -> EvalTokenResponse:
        """Create a fresh evaluation user + allergens atomically and issue a bearer token."""
        user = UserRepository.create_user(
            db,
            email=None,
            password_hash=None,
            is_eval=True,
            city=payload.city,
            diet=payload.diet,
            allergens=list(payload.allergens),
            default_budget=payload.budget,
        )
        token, _ = create_access_token(user.id, is_eval=True)
        return EvalTokenResponse(token=token)

    @staticmethod
    def login(db: Session, payload: LoginRequest) -> AuthTokenResponse:
        user = UserRepository.get_by_email(db, payload.email)
        if (
            user is None
            or user.password_hash is None
            or not verify_password(payload.password, user.password_hash)
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token, expires_in = create_access_token(user.id, is_eval=user.is_eval)
        return AuthTokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=to_user_public(user),
        )

    @staticmethod
    def issue_eval_token(db: Session, payload: EvalTokenRequest) -> EvalTokenResponse:
        """Create a fresh evaluation user + allergens atomically and issue a bearer token."""
        user = UserRepository.create_user(
            db,
            email=None,
            password_hash=None,
            is_eval=True,
            city=payload.city,
            diet=payload.diet,
            allergens=list(payload.allergens),
            default_budget=payload.budget,
        )
        token, _ = create_access_token(user.id, is_eval=True)
        return EvalTokenResponse(token=token)

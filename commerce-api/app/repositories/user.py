"""SQLAlchemy 2.x repository for User and UserAllergen persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.user import User, UserAllergen


class UserRepository:
    """Data-access operations for user accounts and allergen preferences."""

    @staticmethod
    def get_by_id(db: Session, user_id: uuid.UUID) -> User | None:
        stmt = (
            select(User)
            .options(joinedload(User.allergens))
            .where(User.id == user_id)
        )
        return db.scalars(stmt).unique().first()

    @staticmethod
    def get_by_email(db: Session, normalized_email: str) -> User | None:
        stmt = (
            select(User)
            .options(joinedload(User.allergens))
            .where(func.lower(User.email) == normalized_email)
        )
        return db.scalars(stmt).unique().first()

    @staticmethod
    def create_user(
        db: Session,
        *,
        email: str | None,
        password_hash: str | None,
        is_eval: bool,
        city: str,
        diet: str,
        allergens: list[str],
        delivery_address: str | None = None,
        lat: float | None = None,
        lng: float | None = None,
        default_budget: int | None = None,
    ) -> User:
        user = User(
            email=email,
            password_hash=password_hash,
            is_eval=is_eval,
            city=city,
            delivery_address=delivery_address,
            lat=lat,
            lng=lng,
            diet=diet,
            default_budget=default_budget,
        )
        user.allergens = [UserAllergen(allergen=a) for a in allergens]
        db.add(user)
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(user)
        return user

"""Authenticated Cart REST API router (S3.4)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.user import User
from app.schemas.cart import AddCartItemRequest, CartOut, UpdateCartItemRequest
from app.services.cart import CartService

router = APIRouter(prefix="/api/cart", tags=["Cart"])


@router.get(
    "",
    response_model=CartOut,
    status_code=status.HTTP_200_OK,
    summary="View the authenticated user's active cart",
)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Return the active cart without creating database records on GET."""
    cart = CartService.get_cart(db, current_user)
    return CartService.build_cart_out(db, current_user, cart)


@router.post(
    "/items",
    response_model=CartOut,
    status_code=status.HTTP_200_OK,
    summary="Add a dish item to the authenticated user's cart",
)
def add_cart_item(
    payload: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Add or merge a dish line after validating availability, diet, and allergens."""
    try:
        cart = CartService.add_item(
            db,
            current_user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            customizations=payload.customizations,
            replace_cart=payload.replace_cart,
            expected_cart_version=payload.expected_cart_version,
            expected_restaurant_id=payload.expected_restaurant_id,
        )
        result = CartService.build_cart_out(db, current_user, cart)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


@router.patch(
    "/items/{item_id}",
    response_model=CartOut,
    status_code=status.HTTP_200_OK,
    summary="Update quantity of an item in the authenticated user's cart",
)
def update_cart_item(
    item_id: uuid.UUID,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Update item quantity with live dietary, allergen, and open-status checks."""
    try:
        cart = CartService.update_item_quantity(
            db,
            current_user,
            item_id=item_id,
            quantity=payload.quantity,
        )
        result = CartService.build_cart_out(db, current_user, cart)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


@router.delete(
    "/items/{item_id}",
    response_model=CartOut,
    status_code=status.HTTP_200_OK,
    summary="Remove an item from the authenticated user's cart",
)
def delete_cart_item(
    item_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Remove a single line item; clears restaurant binding if cart becomes empty."""
    try:
        cart = CartService.remove_item(
            db,
            current_user,
            item_id=item_id,
        )
        result = CartService.build_cart_out(db, current_user, cart)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


@router.delete(
    "",
    response_model=CartOut,
    status_code=status.HTTP_200_OK,
    summary="Clear all items from the authenticated user's cart",
)
def clear_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    """Remove all cart items and reset restaurant binding."""
    try:
        cart = CartService.clear_cart(db, current_user)
        result = CartService.build_cart_out(db, current_user, cart)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result

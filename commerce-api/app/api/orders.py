"""Authenticated Orders REST API router (S3.5)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.user import User
from app.schemas.order import (
    CancelOrderRequest,
    OrderOut,
    OrderPreviewOut,
    PlaceOrderRequest,
)
from app.services.order import OrderService

router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.post(
    "/preview",
    response_model=OrderPreviewOut,
    status_code=status.HTTP_200_OK,
    summary="Preview the authenticated user's cart and issue a one-time confirmation token",
)
def preview_order(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewOut:
    """Validate cart, calculate totals/ETA, and store only the token hash."""
    try:
        preview = OrderService.preview_order(db, current_user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return preview


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order using a valid one-time confirmation token",
)
def place_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Atomically consume confirmation, create order snapshot, and clear the cart."""
    try:
        order = OrderService.place_order(
            db,
            current_user,
            confirmation_token=payload.confirmation_token,
            budget_approved=payload.budget_approved,
            high_value_approved=payload.high_value_approved,
        )
        result = OrderService.build_order_out(order)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


@router.get(
    "",
    response_model=list[OrderOut],
    status_code=status.HTTP_200_OK,
    summary="List orders belonging to the authenticated user",
)
def list_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    """Return orders owned by the authenticated principal, newest first."""
    orders = OrderService.list_orders(db, current_user)
    return [OrderService.build_order_out(o) for o in orders]


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    status_code=status.HTTP_200_OK,
    summary="Track an order owned by the authenticated user",
)
def get_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Return order snapshot and lifecycle event history (no fabricated rider tracking)."""
    order = OrderService.get_order_for_user(db, current_user, order_id)
    return OrderService.build_order_out(order)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    status_code=status.HTTP_200_OK,
    summary="Cancel an order in PLACED or ACCEPTED status",
)
def cancel_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Cancel an eligible order owned by the authenticated user."""
    try:
        order = OrderService.cancel_order(
            db,
            current_user,
            order_id,
            reason=payload.reason if payload is not None else None,
        )
        result = OrderService.build_order_out(order)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result

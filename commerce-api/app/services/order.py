"""Checkout preview, atomic order placement, tracking, and cancellation service (S3.5)."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode
from app.models.catalog import Dish, Restaurant
from app.models.commerce import (
    Cart,
    CheckoutConfirmation,
    Order,
    OrderEvent,
    OrderItem,
)
from app.models.user import User, UserAllergen
from app.schemas.order import (
    OrderEventOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewItemOut,
    OrderPreviewOut,
)
from app.services.dietary import EMPTY_ALLERGEN_WARNING, validate_dish_for_user
from app.services.eta import (
    ensure_delivery_city_compatible,
    estimate_delivery_eta,
)
from app.services.pricing import (
    calculate_fee_breakdown,
    ensure_approvals_satisfied,
    evaluate_order_approvals,
)

_LISTED_ALLERGEN_NOTE = (
    "Listed allergens reflect catalog metadata only; cross-contact safety is not guaranteed."
)

CANCELLABLE_ORDER_STATUSES: frozenset[str] = frozenset(
    {"PLACED", "ORDER_PLACED", "ACCEPTED", "ORDER_ACCEPTED"}
)

TERMINAL_ORDER_STATUSES: frozenset[str] = frozenset(
    {"DELIVERED", "CANCELLED", "REJECTED", "DELIVERY_FAILED"}
)

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "PLACED": frozenset({"ACCEPTED", "ORDER_ACCEPTED", "CANCELLED", "REJECTED"}),
    "ORDER_PLACED": frozenset({"ACCEPTED", "ORDER_ACCEPTED", "CANCELLED", "REJECTED"}),
    "ACCEPTED": frozenset({"PREPARING", "CANCELLED", "REJECTED"}),
    "ORDER_ACCEPTED": frozenset({"PREPARING", "CANCELLED", "REJECTED"}),
    "PREPARING": frozenset({"PACKED", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY"}),
    "PACKED": frozenset({"READY_FOR_PICKUP", "OUT_FOR_DELIVERY"}),
    "READY_FOR_PICKUP": frozenset({"OUT_FOR_DELIVERY"}),
    "OUT_FOR_DELIVERY": frozenset({"DELIVERED", "DELIVERY_FAILED"}),
    "DELIVERED": frozenset(),
    "CANCELLED": frozenset(),
    "REJECTED": frozenset(),
    "DELIVERY_FAILED": frozenset(),
}


def hash_confirmation_token(token: str) -> str:
    """Compute SHA-256 hex digest of an opaque confirmation token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_confirmation_token() -> tuple[str, str]:
    """Generate a cryptographically random opaque token and its SHA-256 digest."""
    plaintext = secrets.token_urlsafe(32)
    return plaintext, hash_confirmation_token(plaintext)


def compute_profile_hash(user: User, allergens: list[str]) -> str:
    """Compute canonical SHA-256 digest of checkout-relevant user profile fields."""
    payload = {
        "diet": user.diet,
        "allergens": sorted(set(allergens)),
        "city": user.city,
        "delivery_address": user.delivery_address,
        "lat": user.lat,
        "lng": user.lng,
        "default_budget": user.default_budget,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_snapshot_for_comparison(
    *,
    restaurant_id: str,
    restaurant_name: str,
    restaurant_city: str,
    diet_snapshot: str,
    allergens_snapshot: list[str],
    delivery_address: str | None,
    items: list[dict[str, Any]],
    item_subtotal_inr: int,
    delivery_fee_inr: int,
    platform_fee_inr: int,
    tax_inr: int,
    discount_inr: int,
    total_inr: int,
    eta_minutes: int | None,
    eta_is_approximate: bool,
) -> dict[str, Any]:
    """Build a deterministically normalized representation of confirmation-relevant state."""
    normalized_items = []
    for it in items:
        custom_canonical = json.dumps(
            it.get("customizations") or {}, sort_keys=True, separators=(",", ":")
        )
        normalized_items.append(
            {
                "dish_id": it.get("dish_id"),
                "dish_name": it.get("dish_name"),
                "veg_type": it.get("veg_type"),
                "jain_friendly": bool(it.get("jain_friendly")),
                "allergens": sorted(set(it.get("allergens") or [])),
                "unit_price_inr": it.get("unit_price_inr"),
                "quantity": it.get("quantity"),
                "line_total_inr": it.get("line_total_inr"),
                "customizations": custom_canonical,
            }
        )
    normalized_items.sort(
        key=lambda x: (
            str(x["dish_id"]),
            str(x["customizations"]),
            int(x["quantity"] or 0),
        )
    )
    return {
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
        "restaurant_city": restaurant_city,
        "diet_snapshot": diet_snapshot,
        "allergens_snapshot": sorted(set(allergens_snapshot)),
        "delivery_address": delivery_address,
        "items": normalized_items,
        "item_subtotal_inr": item_subtotal_inr,
        "delivery_fee_inr": delivery_fee_inr,
        "platform_fee_inr": platform_fee_inr,
        "tax_inr": tax_inr,
        "discount_inr": discount_inr,
        "total_inr": total_inr,
        "eta_minutes": int(eta_minutes) if eta_minutes is not None else None,
        "eta_is_approximate": bool(eta_is_approximate),
    }


def _allergen_note(allergens: list[str]) -> str:
    return _LISTED_ALLERGEN_NOTE if allergens else EMPTY_ALLERGEN_WARNING


def _load_locked_user_and_allergens(db: Session, user_id: uuid.UUID) -> tuple[User, list[str]]:
    """Lock User row (without outer join) and load current allergen preferences."""
    locked_user = db.scalar(
        select(User).where(User.id == user_id).with_for_update()
    )
    if locked_user is None:
        raise AppError(
            status.HTTP_404_NOT_FOUND,
            ErrorCode.NOT_FOUND,
            "Authenticated user not found.",
        )
    allergens = sorted(
        db.scalars(
            select(UserAllergen.allergen).where(UserAllergen.user_id == user_id)
        ).all()
    )
    return locked_user, allergens


def _evaluate_cart_for_checkout(
    db: Session,
    user: User,
    user_allergens: list[str],
    cart: Cart | None,
) -> tuple[
    Restaurant,
    list[tuple[Any, Dish, int, str]],
    int,
    int,
    list[str],
]:
    """Validate cart non-emptiness, restaurant status, dishes, diet, and allergens."""
    if cart is None or not cart.items or cart.restaurant_id is None:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "Cannot proceed with an empty cart.",
        )

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise AppError(
            status.HTTP_404_NOT_FOUND,
            ErrorCode.NOT_FOUND,
            "Restaurant referenced by cart was not found.",
            details={"restaurant_id": cart.restaurant_id},
        )
    if not restaurant.is_open:
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.RESTAURANT_CLOSED,
            "This restaurant is currently closed and cannot accept orders.",
            details={"restaurant_id": restaurant.id},
        )
    ensure_delivery_city_compatible(user.city, restaurant.city)
    dish_ids = {item.dish_id for item in cart.items}
    dishes = db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
    dishes_by_id = {d.id: d for d in dishes}

    ordered_items = sorted(cart.items, key=lambda i: (i.created_at, str(i.id)))
    validated_lines: list[tuple[Any, Dish, int, str]] = []
    warnings: list[str] = []
    item_subtotal = 0
    item_count = 0

    for item in ordered_items:
        dish = dishes_by_id.get(item.dish_id)
        if dish is None or dish.restaurant_id != restaurant.id:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "A dish in your cart is no longer available from this restaurant.",
                details={"dish_id": item.dish_id, "restaurant_id": restaurant.id},
            )

        res = validate_dish_for_user(
            dish_id=dish.id,
            dish_name=dish.name,
            dish_veg_type=dish.veg_type,
            dish_jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
            user_diet=user.diet,
            user_allergens=user_allergens,
            restaurant_id=restaurant.id,
            restaurant_is_open=restaurant.is_open,
        )
        for w in res.warnings:
            if w not in warnings:
                warnings.append(w)

        line_total = dish.price * item.quantity
        item_subtotal += line_total
        item_count += item.quantity
        validated_lines.append((item, dish, line_total, _allergen_note(list(dish.allergens))))

    return restaurant, validated_lines, item_subtotal, item_count, warnings


class OrderService:
    """Transactional checkout preview, order placement, tracking, and cancellation."""

    @staticmethod
    def preview_order(db: Session, user: User) -> OrderPreviewOut:
        """Validate cart and create an immutable hashed one-time confirmation snapshot.

        Never places an order and never stores the plaintext confirmation token.
        Caller owns commit/rollback.
        """
        locked_user, user_allergens = _load_locked_user_and_allergens(db, user.id)
        cart = db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == locked_user.id)
            .with_for_update()
        )

        restaurant, lines, item_subtotal, item_count, warnings = _evaluate_cart_for_checkout(
            db, locked_user, user_allergens, cart
        )
        assert cart is not None

        fees = calculate_fee_breakdown(item_subtotal)
        approvals = evaluate_order_approvals(
            total_inr=fees.total_inr,
            saved_budget_inr=locked_user.default_budget,
        )
        for w in approvals.warnings:
            if w not in warnings:
                warnings.append(w)

        max_prep_minutes = max(dish.prep_minutes for _, dish, _, _ in lines)
        eta = estimate_delivery_eta(
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            prep_minutes=max_prep_minutes,
            user_lat=locked_user.lat,
            user_lng=locked_user.lng,
            user_city=locked_user.city,
        )

        preview_items = [
            OrderPreviewItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,  # type: ignore[arg-type]
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens),
                allergen_metadata_note=note,
                unit_price_inr=dish.price,
                quantity=item.quantity,
                line_total_inr=line_total,
                customizations=dict(item.customizations_json or {}),
            )
            for item, dish, line_total, note in lines
        ]

        settings = get_settings()
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=settings.checkout_confirmation_ttl_seconds)
        plaintext_token, token_digest = generate_confirmation_token()
        profile_hash = compute_profile_hash(locked_user, user_allergens)

        snapshot_json: dict[str, Any] = {
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "restaurant_city": restaurant.city,
            "diet_snapshot": locked_user.diet,
            "allergens_snapshot": user_allergens,
            "delivery_address": locked_user.delivery_address,
            "items": [pi.model_dump() for pi in preview_items],
            "item_subtotal_inr": fees.item_subtotal_inr,
            "delivery_fee_inr": fees.delivery_fee_inr,
            "platform_fee_inr": fees.platform_fee_inr,
            "tax_inr": fees.tax_inr,
            "discount_inr": fees.discount_inr,
            "total_inr": fees.total_inr,
            "eta_minutes": eta.eta_minutes,
            "eta_is_approximate": eta.eta_is_approximate,
            "eta_note": eta.note,
            "warnings": warnings,
        }

        confirmation = CheckoutConfirmation(
            token_hash=token_digest,
            user_id=locked_user.id,
            cart_id=cart.id,
            cart_version=cart.version,
            profile_hash=profile_hash,
            restaurant_id=restaurant.id,
            requires_budget_approval=approvals.requires_budget_approval,
            requires_high_value_approval=approvals.requires_high_value_approval,
            snapshot_total_inr=fees.total_inr,
            snapshot_json=snapshot_json,
            expires_at=expires_at,
        )
        db.add(confirmation)
        db.flush()

        return OrderPreviewOut(
            cart_id=cart.id,
            cart_version=cart.version,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            restaurant_city=restaurant.city,
            items=preview_items,
            item_count=item_count,
            item_subtotal_inr=fees.item_subtotal_inr,
            delivery_fee_inr=fees.delivery_fee_inr,
            platform_fee_inr=fees.platform_fee_inr,
            tax_inr=fees.tax_inr,
            discount_inr=fees.discount_inr,
            total_inr=fees.total_inr,
            eta_minutes=eta.eta_minutes,
            eta_is_approximate=eta.eta_is_approximate,
            eta_note=eta.note,
            delivery_address=locked_user.delivery_address,
            saved_budget_inr=approvals.saved_budget_inr,
            budget_exceeded=approvals.budget_exceeded,
            requires_budget_approval=approvals.requires_budget_approval,
            requires_high_value_approval=approvals.requires_high_value_approval,
            warnings=warnings,
            confirmation_token=plaintext_token,
            expires_at=expires_at,
        )

    @staticmethod
    def place_order(
        db: Session,
        user: User,
        *,
        confirmation_token: str | None,
        budget_approved: bool = False,
        high_value_approved: bool = False,
    ) -> Order:
        """Atomically consume a one-time confirmation token, place the order, and clear the cart.

        Caller owns commit/rollback.
        """
        if confirmation_token is None or not confirmation_token.strip():
            raise AppError(
                status.HTTP_400_BAD_REQUEST,
                ErrorCode.CONFIRMATION_REQUIRED,
                "A valid confirmation_token from POST /api/orders/preview is required.",
            )

        token_digest = hash_confirmation_token(confirmation_token.strip())
        now = datetime.now(timezone.utc)

        # Lock user first (serializes concurrent placements/profile changes) and cart.
        locked_user, user_allergens = _load_locked_user_and_allergens(db, user.id)
        current_profile_hash = compute_profile_hash(locked_user, user_allergens)

        cart = db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == locked_user.id)
            .with_for_update()
        )

        # Attempt atomic single-use consumption inside the active transaction.
        consumed_conf_id: uuid.UUID | None = None
        if cart is not None and cart.restaurant_id is not None:
            consumed_conf_id = db.scalar(
                update(CheckoutConfirmation)
                .where(
                    CheckoutConfirmation.token_hash == token_digest,
                    CheckoutConfirmation.user_id == locked_user.id,
                    CheckoutConfirmation.cart_id == cart.id,
                    CheckoutConfirmation.cart_version == cart.version,
                    CheckoutConfirmation.profile_hash == current_profile_hash,
                    CheckoutConfirmation.restaurant_id == cart.restaurant_id,
                    CheckoutConfirmation.consumed_at.is_(None),
                    CheckoutConfirmation.expires_at > now,
                )
                .values(consumed_at=now)
                .returning(CheckoutConfirmation.id)
            )

        if consumed_conf_id is None:
            conf = db.scalar(
                select(CheckoutConfirmation).where(
                    CheckoutConfirmation.token_hash == token_digest
                )
            )
            if conf is None:
                raise AppError(
                    status.HTTP_400_BAD_REQUEST,
                    ErrorCode.CONFIRMATION_REQUIRED,
                    "Invalid confirmation token.",
                )
            if conf.user_id != locked_user.id:
                raise AppError(
                    status.HTTP_403_FORBIDDEN,
                    ErrorCode.FORBIDDEN,
                    "This confirmation token does not belong to you.",
                )
            if conf.consumed_at is not None:
                raise AppError(
                    status.HTTP_409_CONFLICT,
                    ErrorCode.CONFIRMATION_REPLAYED,
                    "This confirmation token has already been used.",
                )
            if conf.expires_at <= now:
                raise AppError(
                    status.HTTP_409_CONFLICT,
                    ErrorCode.CONFIRMATION_EXPIRED,
                    "This confirmation token has expired. Please preview your order again.",
                )
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.CART_CHANGED,
                "Your cart or profile changed since preview. Please preview your order again.",
            )

        confirmation = db.get(CheckoutConfirmation, consumed_conf_id)
        if confirmation is None:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.CONFIRMATION_REPLAYED,
                "Confirmation token could not be loaded.",
            )

        # Re-validate live cart, restaurant availability, diet, allergens, and pricing.
        restaurant, lines, item_subtotal, _item_count, _warnings = (
            _evaluate_cart_for_checkout(db, locked_user, user_allergens, cart)
        )
        assert cart is not None

        fees = calculate_fee_breakdown(item_subtotal)
        max_prep_minutes = max(dish.prep_minutes for _, dish, _, _ in lines)
        eta = estimate_delivery_eta(
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            prep_minutes=max_prep_minutes,
            user_lat=locked_user.lat,
            user_lng=locked_user.lng,
            user_city=locked_user.city,
        )

        snapshot = confirmation.snapshot_json or {}
        preview_norm = _normalize_snapshot_for_comparison(
            restaurant_id=str(snapshot.get("restaurant_id") or ""),
            restaurant_name=str(snapshot.get("restaurant_name") or ""),
            restaurant_city=str(snapshot.get("restaurant_city") or ""),
            diet_snapshot=str(snapshot.get("diet_snapshot") or ""),
            allergens_snapshot=list(snapshot.get("allergens_snapshot") or []),
            delivery_address=snapshot.get("delivery_address"),
            items=list(snapshot.get("items") or []),
            item_subtotal_inr=int(snapshot.get("item_subtotal_inr", -1)),
            delivery_fee_inr=int(snapshot.get("delivery_fee_inr", -1)),
            platform_fee_inr=int(snapshot.get("platform_fee_inr", -1)),
            tax_inr=int(snapshot.get("tax_inr", -1)),
            discount_inr=int(snapshot.get("discount_inr", -1)),
            total_inr=int(confirmation.snapshot_total_inr),
            eta_minutes=snapshot.get("eta_minutes"),
            eta_is_approximate=bool(snapshot.get("eta_is_approximate", True)),
        )
        current_norm = _normalize_snapshot_for_comparison(
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            restaurant_city=restaurant.city,
            diet_snapshot=locked_user.diet,
            allergens_snapshot=user_allergens,
            delivery_address=locked_user.delivery_address,
            items=[
                {
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "veg_type": dish.veg_type,
                    "jain_friendly": dish.jain_friendly,
                    "allergens": list(dish.allergens),
                    "unit_price_inr": dish.price,
                    "quantity": item.quantity,
                    "line_total_inr": line_total,
                    "customizations": dict(item.customizations_json or {}),
                }
                for item, dish, line_total, _note in lines
            ],
            item_subtotal_inr=fees.item_subtotal_inr,
            delivery_fee_inr=fees.delivery_fee_inr,
            platform_fee_inr=fees.platform_fee_inr,
            tax_inr=fees.tax_inr,
            discount_inr=fees.discount_inr,
            total_inr=fees.total_inr,
            eta_minutes=eta.eta_minutes,
            eta_is_approximate=eta.eta_is_approximate,
        )
        if preview_norm != current_norm:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.CART_CHANGED,
                "Order details changed since preview. Please preview your order again.",
                details={
                    "preview_total_inr": confirmation.snapshot_total_inr,
                    "current_total_inr": fees.total_inr,
                },
            )

        approvals = evaluate_order_approvals(
            total_inr=fees.total_inr,
            saved_budget_inr=locked_user.default_budget,
        )
        ensure_approvals_satisfied(
            approvals,
            budget_approved=budget_approved,
            high_value_approved=high_value_approved,
        )
        # Also honor approval flags captured at preview time.
        if confirmation.requires_budget_approval and not budget_approved:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.BUDGET_CONFIRMATION_REQUIRED,
                "Order total exceeds your saved budget and requires explicit budget approval.",
                details={"saved_budget_inr": locked_user.default_budget},
            )
        if confirmation.requires_high_value_approval and not high_value_approved:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.HIGH_VALUE_APPROVAL_REQUIRED,
                "Order total requires renewed high-value approval.",
            )

        eta_minutes = eta.eta_minutes
        eta_is_approximate = eta.eta_is_approximate

        order = Order(
            user_id=locked_user.id,
            restaurant_id=restaurant.id,
            restaurant_name_snapshot=restaurant.name,
            restaurant_city_snapshot=restaurant.city,
            confirmation_id=confirmation.id,
            status="PLACED",
            item_subtotal_inr=fees.item_subtotal_inr,
            delivery_fee_inr=fees.delivery_fee_inr,
            platform_fee_inr=fees.platform_fee_inr,
            tax_inr=fees.tax_inr,
            discount_inr=fees.discount_inr,
            total_inr=fees.total_inr,
            eta_minutes=int(eta_minutes) if eta_minutes is not None else None,
            eta_is_approximate=eta_is_approximate,
            delivery_address=locked_user.delivery_address,
            diet_snapshot=locked_user.diet,
            allergens_snapshot=list(user_allergens),
        )
        for item, dish, line_total, _note in lines:
            order.items.append(
                OrderItem(
                    dish_id=dish.id,
                    dish_name_snapshot=dish.name,
                    unit_price_inr=dish.price,
                    quantity=item.quantity,
                    line_total_inr=line_total,
                    customizations_snapshot=dict(item.customizations_json or {}),
                    veg_type_snapshot=dish.veg_type,
                    jain_friendly_snapshot=dish.jain_friendly,
                    allergens_snapshot=list(dish.allergens),
                )
            )
        order.events.append(
            OrderEvent(
                from_status=None,
                to_status="PLACED",
                note="Order placed after explicit confirmation.",
            )
        )
        db.add(order)
        db.flush()

        # Clear cart atomically (items cleared and flushed BEFORE resetting restaurant_id).
        cart.items.clear()
        db.flush()
        cart.restaurant_id = None
        cart.version += 1
        db.flush()

        return db.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.id == order.id)
        ).one()

    @staticmethod
    def list_orders(db: Session, user: User) -> list[Order]:
        stmt = (
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.user_id == user.id)
            .order_by(Order.created_at.desc(), Order.id.desc())
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_order_for_user(db: Session, user: User, order_id: uuid.UUID) -> Order:
        order = db.scalar(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.id == order_id)
        )
        if order is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Order not found.",
                details={"order_id": str(order_id)},
            )
        if order.user_id != user.id:
            raise AppError(
                status.HTTP_403_FORBIDDEN,
                ErrorCode.FORBIDDEN,
                "You do not have permission to access this order.",
            )
        return order

    @staticmethod
    def cancel_order(
        db: Session,
        user: User,
        order_id: uuid.UUID,
        *,
        reason: str | None = None,
    ) -> Order:
        """Cancel an order belonging to the user if in PLACED or ACCEPTED state."""
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )
        if order is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Order not found.",
                details={"order_id": str(order_id)},
            )
        if order.user_id != user.id:
            raise AppError(
                status.HTTP_403_FORBIDDEN,
                ErrorCode.FORBIDDEN,
                "You do not have permission to cancel this order.",
            )
        if order.status not in CANCELLABLE_ORDER_STATUSES:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.INVALID_ORDER_STATE,
                f"Order cannot be cancelled while in '{order.status}' status.",
                details={
                    "order_id": str(order.id),
                    "current_status": order.status,
                    "cancellable_statuses": sorted(CANCELLABLE_ORDER_STATUSES),
                },
            )

        previous_status = order.status
        order.status = "CANCELLED"
        note = reason.strip() if reason and reason.strip() else "Cancelled by customer."
        db.add(
            OrderEvent(
                order_id=order.id,
                from_status=previous_status,
                to_status="CANCELLED",
                note=note,
            )
        )
        db.flush()

        return db.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.id == order.id)
        ).one()

    @staticmethod
    def list_orders_for_operator(
        db: Session,
        *,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[Order]:
        stmt = select(Order).options(selectinload(Order.items), selectinload(Order.events))
        if status_filter:
            stmt = stmt.where(Order.status == status_filter)
        stmt = stmt.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit)
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_order_by_id(db: Session, order_id: uuid.UUID) -> Order:
        order = db.scalar(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.id == order_id)
        )
        if order is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Order not found.",
                details={"order_id": str(order_id)},
            )
        return order

    @staticmethod
    def transition_order_status(
        db: Session,
        order_id: uuid.UUID,
        *,
        target_status: str,
        note: str | None = None,
    ) -> Order:
        """Advance an order along valid lifecycle states (operator-only).

        Records explicit OrderEvent audit row with backend timestamp.
        Rejects invalid/backward/terminal transitions with 409 INVALID_ORDER_STATE.
        """
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )
        if order is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Order not found.",
                details={"order_id": str(order_id)},
            )

        allowed_targets = ALLOWED_ORDER_TRANSITIONS.get(order.status, frozenset())
        if target_status not in allowed_targets:
            raise AppError(
                status.HTTP_409_CONFLICT,
                ErrorCode.INVALID_ORDER_STATE,
                f"Cannot transition order from '{order.status}' to '{target_status}'.",
                details={
                    "order_id": str(order.id),
                    "current_status": order.status,
                    "requested_status": target_status,
                    "allowed_next_statuses": sorted(allowed_targets),
                },
            )

        previous_status = order.status
        order.status = target_status
        clean_note = (
            note.strip()
            if note and note.strip()
            else f"Status updated from {previous_status} to {target_status}."
        )
        db.add(
            OrderEvent(
                order_id=order.id,
                from_status=previous_status,
                to_status=target_status,
                note=clean_note,
            )
        )
        db.flush()

        return db.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.events))
            .where(Order.id == order.id)
        ).one()

    @staticmethod
    def build_order_out(order: Order) -> OrderOut:
        """Serialize an Order ORM instance into OrderOut using immutable snapshots."""
        sorted_items = sorted(order.items, key=lambda i: (i.dish_id, str(i.id)))
        sorted_events = sorted(order.events, key=lambda e: (e.created_at, str(e.id)))
        preferred_order = [
            "ORDER_ACCEPTED",
            "ACCEPTED",
            "PREPARING",
            "PACKED",
            "READY_FOR_PICKUP",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
            "REJECTED",
            "CANCELLED",
            "DELIVERY_FAILED",
        ]
        allowed_set = ALLOWED_ORDER_TRANSITIONS.get(order.status, frozenset())
        ordered_allowed = [s for s in preferred_order if s in allowed_set]
        for extra in sorted(allowed_set):
            if extra not in ordered_allowed:
                ordered_allowed.append(extra)
        return OrderOut(
            id=order.id,
            restaurant_id=order.restaurant_id,
            restaurant_name=order.restaurant_name_snapshot,
            restaurant_city=order.restaurant_city_snapshot,
            status=order.status,  # type: ignore[arg-type]
            item_subtotal_inr=order.item_subtotal_inr,
            delivery_fee_inr=order.delivery_fee_inr,
            platform_fee_inr=order.platform_fee_inr,
            tax_inr=order.tax_inr,
            discount_inr=order.discount_inr,
            total_inr=order.total_inr,
            eta_minutes=order.eta_minutes,
            eta_is_approximate=order.eta_is_approximate,
            delivery_address=order.delivery_address,
            diet_snapshot=order.diet_snapshot,
            allergens_snapshot=list(order.allergens_snapshot),
            items=[
                OrderItemOut(
                    id=item.id,
                    dish_id=item.dish_id,
                    dish_name=item.dish_name_snapshot,
                    unit_price_inr=item.unit_price_inr,
                    quantity=item.quantity,
                    line_total_inr=item.line_total_inr,
                    customizations=dict(item.customizations_snapshot or {}),
                    veg_type=item.veg_type_snapshot,  # type: ignore[arg-type]
                    jain_friendly=item.jain_friendly_snapshot,
                    allergens=list(item.allergens_snapshot),
                    allergen_metadata_note=_allergen_note(list(item.allergens_snapshot)),
                )
                for item in sorted_items
            ],
            events=[
                OrderEventOut(
                    id=ev.id,
                    from_status=ev.from_status,  # type: ignore[arg-type]
                    to_status=ev.to_status,  # type: ignore[arg-type]
                    note=ev.note,
                    created_at=ev.created_at,
                )
                for ev in sorted_events
            ],
            allowed_next_statuses=ordered_allowed,  # type: ignore[arg-type]
            created_at=order.created_at,
            updated_at=order.updated_at,
        )

"""Cart operations and deterministic cart guardrails."""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, ErrorCode
from app.models.catalog import Dish, Restaurant
from app.models.commerce import Cart, CartItem, canonical_customization_hash
from app.models.user import User
from app.schemas.cart import CartItemOut, CartOut
from app.schemas.catalog import RestaurantSummary
from app.services.dietary import EMPTY_ALLERGEN_WARNING, validate_dish_for_user
from app.services.pricing import evaluate_order_approvals

_MAX_CUSTOMIZATION_BYTES = 4096
_MAX_CUSTOMIZATION_DEPTH = 4
_LISTED_ALLERGEN_NOTE = (
    "Listed allergens reflect catalog metadata only; cross-contact safety is not guaranteed."
)


def _validate_quantity(quantity: object) -> int:
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "Quantity must be a positive integer.",
        )
    return quantity


def _check_json_depth(value: Any, current_depth: int = 1) -> None:
    if current_depth > _MAX_CUSTOMIZATION_DEPTH:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            f"Customizations nesting depth cannot exceed {_MAX_CUSTOMIZATION_DEPTH}.",
        )
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise AppError(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    ErrorCode.VALIDATION_ERROR,
                    "Customization keys must be strings.",
                )
            _check_json_depth(v, current_depth + 1)
    elif isinstance(value, list):
        for elem in value:
            _check_json_depth(elem, current_depth + 1)


def _validate_customizations(customizations: dict[str, Any] | None) -> dict[str, Any]:
    if customizations is None:
        return {}
    if not isinstance(customizations, dict):
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "Customizations must be a JSON object.",
        )
    _check_json_depth(customizations)
    try:
        serialized = json.dumps(
            customizations,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "Customizations must contain only valid finite JSON values.",
        ) from exc

    if len(serialized.encode("utf-8")) > _MAX_CUSTOMIZATION_BYTES:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            f"Customizations payload exceeds {_MAX_CUSTOMIZATION_BYTES} bytes.",
        )
    return customizations


class CartService:
    """Transactional cart operations. The caller owns commit/rollback."""

    @staticmethod
    def get_or_create_cart(db: Session, user: User) -> Cart:
        """Serialize first-cart creation by locking the user row, then return locked cart."""
        locked_user = db.scalar(
            select(User).where(User.id == user.id).with_for_update()
        )
        if locked_user is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "User not found.",
            )

        cart = db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == user.id)
            .with_for_update()
        )
        if cart is None:
            cart = Cart(user_id=user.id)
            db.add(cart)
            db.flush()
            cart = db.scalars(
                select(Cart)
                .options(selectinload(Cart.items))
                .where(Cart.id == cart.id)
                .with_for_update()
            ).one()

        return cart

    @staticmethod
    def get_cart(db: Session, user: User) -> Cart | None:
        """Read-only lookup for the user's active cart (never creates DB records)."""
        return db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == user.id)
        )

    @staticmethod
    def _load_locked_cart_for_mutation(db: Session, user: User) -> Cart:
        cart = db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == user.id)
            .with_for_update()
        )
        if cart is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Cart item not found.",
            )
        return cart

    @staticmethod
    def _reload_cart(db: Session, cart_id: uuid.UUID) -> Cart:
        return db.scalars(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.id == cart_id)
        ).one()

    @staticmethod
    def add_item(
        db: Session,
        user: User,
        *,
        dish_id: str,
        quantity: int = 1,
        customizations: dict[str, Any] | None = None,
        replace_cart: bool = False,
        expected_cart_version: int | None = None,
        expected_restaurant_id: str | None = None,
    ) -> Cart:
        """Add a dish line to the user's cart with deterministic guardrails."""
        qty = _validate_quantity(quantity)
        validated_customizations = _validate_customizations(customizations)

        dish = db.get(Dish, dish_id)
        if dish is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Dish not found.",
                details={"dish_id": dish_id},
            )

        restaurant = db.get(Restaurant, dish.restaurant_id)
        if restaurant is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Restaurant not found.",
                details={"restaurant_id": dish.restaurant_id},
            )

        validate_dish_for_user(
            dish_id=dish.id,
            dish_name=dish.name,
            dish_veg_type=dish.veg_type,
            dish_jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
            user_diet=user.diet,
            user_allergens=[a.allergen for a in user.allergens],
            restaurant_id=restaurant.id,
            restaurant_is_open=restaurant.is_open,
        )

        # Single locked acquisition (user row + cart row + items).
        cart = CartService.get_or_create_cart(db, user)

        if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id:
            if not replace_cart:
                current_restaurant = db.get(Restaurant, cart.restaurant_id)
                current_name = (
                    current_restaurant.name
                    if current_restaurant is not None
                    else cart.restaurant_id
                )
                raise AppError(
                    status.HTTP_409_CONFLICT,
                    ErrorCode.CART_RESTAURANT_CONFLICT,
                    f"Replace cart items? Your cart contains dishes from {current_name}.",
                    details={
                        "cart_version": cart.version,
                        "cart_restaurant_id": cart.restaurant_id,
                        "cart_restaurant_name": current_name,
                        "requested_restaurant_id": restaurant.id,
                        "requested_restaurant_name": restaurant.name,
                    },
                )
            if (
                expected_cart_version is None
                or expected_restaurant_id is None
                or isinstance(expected_cart_version, bool)
            ):
                raise AppError(
                    status.HTTP_409_CONFLICT,
                    ErrorCode.CART_CHANGED,
                    "Replacing the cart requires expected_cart_version and expected_restaurant_id.",
                    details={
                        "cart_version": cart.version,
                        "cart_restaurant_id": cart.restaurant_id,
                    },
                )
            if (
                expected_cart_version != cart.version
                or expected_restaurant_id != cart.restaurant_id
            ):
                raise AppError(
                    status.HTTP_409_CONFLICT,
                    ErrorCode.CART_CHANGED,
                    "Your cart changed since you last viewed it. Refresh your cart before replacing items.",
                    details={
                        "expected_cart_version": expected_cart_version,
                        "current_cart_version": cart.version,
                        "expected_restaurant_id": expected_restaurant_id,
                        "current_restaurant_id": cart.restaurant_id,
                    },
                )
            # Clear existing items and flush BEFORE updating carts.restaurant_id
            # to satisfy the composite FK (cart_id, restaurant_id) -> carts(id, restaurant_id).
            cart.items.clear()
            db.flush()

        cart.restaurant_id = restaurant.id

        customization_hash = canonical_customization_hash(validated_customizations)
        existing = next(
            (
                item
                for item in cart.items
                if item.dish_id == dish.id
                and item.customization_hash == customization_hash
            ),
            None,
        )

        if existing is not None:
            existing.quantity += qty
        else:
            cart.items.append(
                CartItem(
                    restaurant_id=restaurant.id,
                    dish_id=dish.id,
                    quantity=qty,
                    customizations_json=validated_customizations,
                    customization_hash=customization_hash,
                )
            )

        cart.version += 1
        db.flush()
        return CartService._reload_cart(db, cart.id)

    @staticmethod
    def update_item_quantity(
        db: Session,
        user: User,
        *,
        item_id: uuid.UUID,
        quantity: int,
    ) -> Cart:
        """Update the quantity of a line item belonging to the authenticated user."""
        qty = _validate_quantity(quantity)
        cart = CartService._load_locked_cart_for_mutation(db, user)

        item = next((i for i in cart.items if i.id == item_id), None)
        if item is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Cart item not found.",
                details={"item_id": str(item_id)},
            )

        dish = db.get(Dish, item.dish_id)
        restaurant = db.get(Restaurant, item.restaurant_id)
        if dish is None or restaurant is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Referenced catalog record no longer exists.",
            )

        validate_dish_for_user(
            dish_id=dish.id,
            dish_name=dish.name,
            dish_veg_type=dish.veg_type,
            dish_jain_friendly=dish.jain_friendly,
            dish_allergens=dish.allergens,
            user_diet=user.diet,
            user_allergens=[a.allergen for a in user.allergens],
            restaurant_id=restaurant.id,
            restaurant_is_open=restaurant.is_open,
        )

        item.quantity = qty
        cart.version += 1
        db.flush()
        return CartService._reload_cart(db, cart.id)

    @staticmethod
    def remove_item(
        db: Session,
        user: User,
        *,
        item_id: uuid.UUID,
    ) -> Cart:
        """Remove a line item from the user's cart; clears restaurant_id when empty."""
        cart = CartService._load_locked_cart_for_mutation(db, user)

        item = next((i for i in cart.items if i.id == item_id), None)
        if item is None:
            raise AppError(
                status.HTTP_404_NOT_FOUND,
                ErrorCode.NOT_FOUND,
                "Cart item not found.",
                details={"item_id": str(item_id)},
            )

        cart.items.remove(item)
        db.flush()

        if not cart.items:
            cart.restaurant_id = None

        cart.version += 1
        db.flush()
        return CartService._reload_cart(db, cart.id)

    @staticmethod
    def clear_cart(db: Session, user: User) -> Cart | None:
        """Remove all items and reset restaurant binding if a cart exists."""
        cart = db.scalar(
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == user.id)
            .with_for_update()
        )
        if cart is None:
            return None

        if cart.items or cart.restaurant_id is not None:
            cart.items.clear()
            db.flush()
            cart.restaurant_id = None
            cart.version += 1
            db.flush()

        return CartService._reload_cart(db, cart.id)

    @staticmethod
    def invalidate_cart_for_profile_change(
        db: Session,
        user_id: uuid.UUID,
    ) -> None:
        """Invalidate pending checkout snapshots after profile changes."""
        db.execute(
            update(Cart)
            .where(Cart.user_id == user_id)
            .values(version=Cart.version + 1, updated_at=func.now())
        )
        db.flush()

    @staticmethod
    def build_cart_out(db: Session, user: User, cart: Cart | None) -> CartOut:
        """Build a CartOut response including prices, budget indicator, and warnings."""
        if cart is None:
            return CartOut(
                cart_id=None,
                restaurant=None,
                items=[],
                item_count=0,
                item_subtotal_inr=0,
                version=0,
                saved_budget_inr=user.default_budget,
                budget_exceeded=False,
                warnings=[],
            )

        restaurant: Restaurant | None = (
            db.get(Restaurant, cart.restaurant_id)
            if cart.restaurant_id is not None
            else None
        )
        restaurant_summary = (
            RestaurantSummary.model_validate(restaurant)
            if restaurant is not None
            else None
        )

        dish_ids = {item.dish_id for item in cart.items}
        dishes_by_id: dict[str, Dish] = {}
        if dish_ids:
            rows = db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
            dishes_by_id = {d.id: d for d in rows}

        user_allergens = [ua.allergen for ua in user.allergens]
        ordered_items = sorted(cart.items, key=lambda i: (i.created_at, str(i.id)))

        item_outs: list[CartItemOut] = []
        warnings: list[str] = []
        item_subtotal = 0
        item_count = 0

        for item in ordered_items:
            dish = dishes_by_id.get(item.dish_id)
            if dish is None:
                continue

            line_total = dish.price * item.quantity
            item_subtotal += line_total
            item_count += item.quantity

            allergen_note = (
                _LISTED_ALLERGEN_NOTE if dish.allergens else EMPTY_ALLERGEN_WARNING
            )
            if not dish.allergens and EMPTY_ALLERGEN_WARNING not in warnings:
                warnings.append(EMPTY_ALLERGEN_WARNING)

            # Surface post-add conflicts (e.g., after profile change or closure) as
            # warnings on GET so the user can inspect and remove conflicting items.
            try:
                validate_dish_for_user(
                    dish_id=dish.id,
                    dish_name=dish.name,
                    dish_veg_type=dish.veg_type,
                    dish_jain_friendly=dish.jain_friendly,
                    dish_allergens=dish.allergens,
                    user_diet=user.diet,
                    user_allergens=user_allergens,
                    restaurant_id=restaurant.id if restaurant is not None else item.restaurant_id,
                    restaurant_is_open=restaurant.is_open if restaurant is not None else False,
                )
            except AppError as err:
                if err.message not in warnings:
                    warnings.append(err.message)

            item_outs.append(
                CartItemOut(
                    id=item.id,
                    dish_id=dish.id,
                    dish_name=dish.name,
                    veg_type=dish.veg_type,  # type: ignore[arg-type]
                    jain_friendly=dish.jain_friendly,
                    spice_level=dish.spice_level,
                    allergens=list(dish.allergens),
                    allergen_metadata_note=allergen_note,
                    unit_price_inr=dish.price,
                    quantity=item.quantity,
                    line_total_inr=line_total,
                    customizations=dict(item.customizations_json or {}),
                )
            )

        approvals = evaluate_order_approvals(
            total_inr=item_subtotal,
            saved_budget_inr=user.default_budget,
        )
        for warning in approvals.warnings:
            if warning not in warnings:
                warnings.append(warning)

        return CartOut(
            cart_id=cart.id,
            restaurant=restaurant_summary,
            items=item_outs,
            item_count=item_count,
            item_subtotal_inr=item_subtotal,
            version=cart.version,
            saved_budget_inr=user.default_budget,
            budget_exceeded=approvals.budget_exceeded,
            warnings=warnings,
        )

"""Configurable pricing, saved-budget, and high-value approval policies."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError, ErrorCode


@dataclass(frozen=True)
class PriceBreakdown:
    """Integer INR breakdown with zero-default configurable fee components."""

    item_subtotal_inr: int
    delivery_fee_inr: int
    platform_fee_inr: int
    tax_inr: int
    discount_inr: int
    total_inr: int


@dataclass(frozen=True)
class ApprovalEvaluation:
    """Independent saved-budget and configurable high-value approval checks."""

    saved_budget_inr: int | None
    budget_exceeded: bool
    requires_budget_approval: bool
    high_value_enabled: bool
    high_value_threshold_inr: int
    requires_high_value_approval: bool
    warnings: tuple[str, ...]


def calculate_fee_breakdown(item_subtotal_inr: int) -> PriceBreakdown:
    """Compute order totals using configurable fee settings (zero by default)."""
    if item_subtotal_inr < 0:
        raise AppError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_ERROR,
            "item_subtotal_inr cannot be negative.",
        )

    settings = get_settings()
    delivery_fee = settings.delivery_fee_inr
    platform_fee = settings.platform_fee_inr
    tax = (item_subtotal_inr * settings.tax_rate_bps) // 10_000
    gross = item_subtotal_inr + delivery_fee + platform_fee + tax
    discount = min(settings.discount_inr, gross)
    total = gross - discount

    return PriceBreakdown(
        item_subtotal_inr=item_subtotal_inr,
        delivery_fee_inr=delivery_fee,
        platform_fee_inr=platform_fee,
        tax_inr=tax,
        discount_inr=discount,
        total_inr=total,
    )


def evaluate_order_approvals(
    *,
    total_inr: int,
    saved_budget_inr: int | None,
) -> ApprovalEvaluation:
    """Evaluate saved-budget warning/approval separately from high-value approval."""
    settings = get_settings()
    warnings: list[str] = []

    budget_exceeded = saved_budget_inr is not None and total_inr > saved_budget_inr
    if budget_exceeded:
        warnings.append(
            f"Order total (₹{total_inr}) exceeds your saved budget (₹{saved_budget_inr})."
        )

    high_value_enabled = settings.high_value_confirmation_enabled
    threshold = settings.high_value_threshold_inr
    requires_high_value = high_value_enabled and total_inr > threshold
    if requires_high_value:
        warnings.append(
            f"Order total (₹{total_inr}) exceeds the high-value threshold (₹{threshold}) "
            "and requires renewed explicit approval."
        )

    return ApprovalEvaluation(
        saved_budget_inr=saved_budget_inr,
        budget_exceeded=budget_exceeded,
        requires_budget_approval=budget_exceeded,
        high_value_enabled=high_value_enabled,
        high_value_threshold_inr=threshold,
        requires_high_value_approval=requires_high_value,
        warnings=tuple(warnings),
    )


def ensure_approvals_satisfied(
    evaluation: ApprovalEvaluation,
    *,
    budget_approved: bool,
    high_value_approved: bool,
) -> None:
    """Enforce separate budget and high-value approval requirements."""
    if evaluation.requires_budget_approval and not budget_approved:
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.BUDGET_CONFIRMATION_REQUIRED,
            "Order total exceeds your saved budget and requires explicit budget approval.",
            details={
                "saved_budget_inr": evaluation.saved_budget_inr,
            },
        )
    if evaluation.requires_high_value_approval and not high_value_approved:
        raise AppError(
            status.HTTP_409_CONFLICT,
            ErrorCode.HIGH_VALUE_APPROVAL_REQUIRED,
            (
                f"Order total exceeds ₹{evaluation.high_value_threshold_inr} and requires "
                "renewed high-value approval."
            ),
            details={"threshold_inr": evaluation.high_value_threshold_inr},
        )

"""Pydantic API schemas for the Genie Agent backend."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]
AllergenTag = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


class EvalTokenProxyRequest(BaseModel):
    """Exact Commerce API POST /api/eval/token request contract."""

    model_config = ConfigDict(extra="forbid")

    diet: DietType
    allergens: list[AllergenTag] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=100)
    budget: int | None = Field(default=None, ge=0)


class EvalTokenProxyResponse(BaseModel):
    """Exact Commerce API POST /api/eval/token response contract."""

    token: str


class ChatRequest(BaseModel):
    """Request payload for POST /api/agent/chat."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=100)


class ToolActivity(BaseModel):
    """Visible, non-sensitive summary of an MCP tool call."""

    tool_name: str
    arguments: dict[str, Any]
    status: Literal["success", "error", "blocked"]
    summary: str


class ChatResponse(BaseModel):
    """Structured response from POST /api/agent/chat."""

    session_id: str
    reply: str
    tool_activity: list[ToolActivity] = Field(default_factory=list)
    cart: dict[str, Any] | None = None
    pending_preview: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)


class ConfirmOrderRequest(BaseModel):
    """Explicit UI confirmation payload to place a previewed order."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=100)
    preview_id: str = Field(min_length=1, max_length=100)
    budget_approved: bool = False
    high_value_approved: bool = False


class AddCartItemProxyRequest(BaseModel):
    """UI cart action forwarded through MCP add_to_cart."""

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1)
    customizations: dict[str, Any] = Field(default_factory=dict)
    replace_cart: bool = False
    expected_cart_version: int | None = Field(default=None, ge=1)
    expected_restaurant_id: str | None = Field(default=None, min_length=1, max_length=16)


class CancelOrderProxyRequest(BaseModel):
    """UI order cancellation forwarded through MCP cancel_order."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)

"""Evaluation token REST router (S2.3 exact contract)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


@router.post(
    "/token",
    response_model=EvalTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Create a fresh evaluation profile and return a bearer token",
)
def create_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh evaluation user and issue a signed bearer token."""
    return AuthService.issue_eval_token(db, payload)

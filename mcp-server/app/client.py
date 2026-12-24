"""Async HTTP client forwarding authenticated MCP tool calls to Commerce API."""

from __future__ import annotations

from typing import Any

import httpx

from app.auth import get_current_principal
from app.config import get_settings


class CommerceAPIError(Exception):
    """Structured error returned when a Commerce API call fails."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "status_code": self.status_code,
                "details": self.details,
            }
        }


class CommerceAPIClient:
    """Thin async client wrapping Twiggy Commerce REST API.

    Never connects directly to PostgreSQL and never logs bearer credentials.
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.commerce_api_base_url).rstrip("/")
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.commerce_api_timeout_seconds
        )
        self.transport = transport

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        bearer_token: str | None = None,
    ) -> Any:
        token = bearer_token if bearer_token is not None else get_current_principal().bearer_token
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        clean_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                resp = await client.request(
                    method,
                    path,
                    params=clean_params,
                    json=json_body,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise CommerceAPIError(
                status_code=504,
                code="UPSTREAM_TIMEOUT",
                message="Commerce API request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            raise CommerceAPIError(
                status_code=502,
                code="UPSTREAM_UNAVAILABLE",
                message="Unable to reach Commerce API.",
            ) from exc

        if resp.is_success:
            return resp.json()

        # Preserve backend standardized error envelope without exposing stack traces.
        try:
            payload = resp.json()
        except ValueError:
            payload = {}

        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            err = payload["error"]
            raise CommerceAPIError(
                status_code=resp.status_code,
                code=str(err.get("code") or "COMMERCE_API_ERROR"),
                message=str(err.get("message") or "Commerce API request failed."),
                details=err.get("details") if isinstance(err.get("details"), dict) else {},
            )

        raise CommerceAPIError(
            status_code=resp.status_code,
            code="COMMERCE_API_ERROR",
            message="Commerce API request failed.",
        )


_client_override: CommerceAPIClient | None = None


def set_commerce_client_override(client: CommerceAPIClient | None) -> None:
    """Test hook for injecting an ASGI/mocked httpx transport."""
    global _client_override
    _client_override = client


def get_commerce_client() -> CommerceAPIClient:
    if _client_override is not None:
        return _client_override
    return CommerceAPIClient()

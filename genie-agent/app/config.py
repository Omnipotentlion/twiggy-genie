"""Environment-driven configuration for the Twiggy Genie Agent backend."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-in-production-32bytes"


class Settings(BaseSettings):
    """Settings loaded from environment variables or .env file."""

    app_env: str = "development"
    jwt_secret_key: str = _DEV_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"

    # Remote MCP server (Streamable HTTP)
    mcp_server_url: str = "http://localhost:8001/mcp"
    mcp_timeout_seconds: float = Field(default=20.0, gt=0)

    # Commerce API (used ONLY for /api/eval/token & auth bootstrap)
    commerce_api_base_url: str = "http://localhost:8000"
    operator_api_key: str = "dev-operator-key-change-in-production"

    # Gemini API (server-side secret only)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_model_priority: str = "gemini-3.5-flash-lite,gemini-4-hydrogen,gemini-helium"
    gemini_max_retries: int = Field(default=2, ge=0, le=5)
    gemini_retry_base_seconds: float = Field(default=1.5, gt=0)

    # Orchestration & session limits
    agent_max_tool_rounds: int = Field(default=8, ge=1, le=10)
    session_ttl_seconds: int = Field(default=3600, gt=0)
    session_max_messages: int = Field(default=40, ge=4, le=200)

    # CORS origins (comma-separated)
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Server bind
    agent_host: str = "0.0.0.0"
    agent_port: int = Field(default=8002, ge=1, le=65535)

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_model_priority_list(self) -> list[str]:
        models = [m.strip() for m in self.gemini_model_priority.split(",") if m.strip()]
        return models if models else [self.gemini_model]

    @model_validator(mode="after")
    def _validate_security_settings(self) -> "Settings":
        if self.app_env.lower() == "production":
            if (
                not self.jwt_secret_key
                or self.jwt_secret_key == _DEV_DEFAULT_JWT_SECRET
                or "change-me" in self.jwt_secret_key.lower()
                or len(self.jwt_secret_key.encode("utf-8")) < 32
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong >=32-byte secret in production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

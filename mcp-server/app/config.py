"""Environment-driven configuration for the Twiggy Genie Remote MCP Server."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-in-production-32bytes"


class Settings(BaseSettings):
    """MCP server settings loaded from environment variables or .env."""

    app_env: str = "development"
    jwt_secret_key: str = _DEV_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    commerce_api_base_url: str = "http://localhost:8000"
    commerce_api_timeout_seconds: float = Field(default=15.0, gt=0)
    mcp_host: str = "0.0.0.0"
    mcp_port: int = Field(default=8001, ge=1, le=65535)
    mcp_path: str = "/mcp"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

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

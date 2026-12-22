"""Environment-driven application configuration."""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-in-production-32bytes"


class Settings(BaseSettings):
    """Settings loaded from environment variables or root .env file."""

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://twiggy:twiggy_dev_password@localhost:5432/twiggy_genie"
    jwt_secret_key: str = _DEV_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _validate_security_settings(self) -> "Settings":
        if self.jwt_expire_minutes <= 0:
            raise ValueError("jwt_expire_minutes must be positive.")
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

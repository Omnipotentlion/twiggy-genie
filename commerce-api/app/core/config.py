"""Environment-driven application configuration."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_DEFAULT_JWT_SECRET = "dev-only-insecure-secret-change-in-production-32bytes"
_DEV_DEFAULT_OPERATOR_KEY = "dev-operator-key-change-in-production"


class Settings(BaseSettings):
    """Settings loaded from environment variables or root .env file."""

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://twiggy:twiggy_dev_password@localhost:5432/twiggy_genie"
    jwt_secret_key: str = _DEV_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    operator_api_key: str = _DEV_DEFAULT_OPERATOR_KEY

    # Configurable zero-default commercial fee components (do not invent fees)
    delivery_fee_inr: int = Field(default=0, ge=0)
    platform_fee_inr: int = Field(default=0, ge=0)
    tax_rate_bps: int = Field(default=0, ge=0, le=10_000)
    discount_inr: int = Field(default=0, ge=0)

    # Configurable high-value approval policy (M5: enabled by default at > ₹2,000)
    high_value_confirmation_enabled: bool = True
    high_value_threshold_inr: int = Field(default=2000, ge=0)
    checkout_confirmation_ttl_seconds: int = Field(default=600, gt=0)

    # Documented ETA estimation assumptions
    eta_average_speed_kmh: float = Field(default=25.0, gt=0)
    eta_min_travel_minutes: int = Field(default=5, ge=0)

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
            if (
                not self.operator_api_key
                or self.operator_api_key == _DEV_DEFAULT_OPERATOR_KEY
                or "change-in-production" in self.operator_api_key.lower()
                or len(self.operator_api_key.encode("utf-8")) < 16
            ):
                raise ValueError(
                    "OPERATOR_API_KEY must be set to a strong >=16-byte key in production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

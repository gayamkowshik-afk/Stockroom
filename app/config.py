"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache
from typing import Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-only-insecure-secret-never-use-this-in-production"
PLACEHOLDER_ADMIN_PASSWORD = "change-me-please-123"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./stockroom.db"
    secret_key: str = INSECURE_DEFAULT_SECRET
    access_token_expire_minutes: int = Field(default=60, ge=1)
    admin_username: str = "admin"
    admin_password: str | None = None
    bcrypt_rounds: int = Field(default=12, ge=4, le=16)

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        # Hosting providers hand out postgres:// or postgresql:// URLs. SQLAlchemy has to be told
        # to use the psycopg (v3) driver that this project installs.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @field_validator("admin_password")
    @classmethod
    def _empty_password_means_unset(cls, value: str | None) -> str | None:
        return value or None

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> Self:
        if self.is_production:
            if self.secret_key == INSECURE_DEFAULT_SECRET or len(self.secret_key) < 32:
                raise ValueError(
                    "SECRET_KEY must be a random value of at least 32 characters in production"
                )
            if self.admin_password == PLACEHOLDER_ADMIN_PASSWORD:
                raise ValueError("Change ADMIN_PASSWORD from the placeholder value in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

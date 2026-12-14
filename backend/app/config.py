from __future__ import annotations

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets must come from the environment."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"  # development | staging | production
    database_url: str = "postgresql+psycopg://localhost:5432/messenger"
    public_origin: str = "http://localhost:8080"
    trusted_origins: str = "http://localhost:8080,http://127.0.0.1:8080"
    app_secret_key: str = ""
    webhook_allow_private: bool = False

    # One deployment = one customer workspace.  The tenants table remains the
    # internal storage boundary, but the product exposes only this workspace.
    single_tenant: bool = True
    instance_slug: str = "main"
    instance_name: str = "Denvoy"
    instance_admin_email: str = ""
    allow_public_signup: bool = True

    session_idle_days: int = 7
    session_absolute_days: int = 30
    invitation_ttl_hours: int = 48
    reset_ttl_minutes: int = 30

    session_cookie: str = "dv_session"
    csrf_cookie: str = "dv_csrf"
    cookie_secure: bool = False
    cookie_domain: str | None = None

    max_group_members: int = 50
    max_message_chars: int = 8000
    history_page_default: int = 50
    history_page_max: int = 200

    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:ops@example.com"

    webhook_connect_timeout: float = 5.0
    webhook_read_timeout: float = 10.0
    webhook_max_attempts: int = 8

    @property
    def allowed_origins(self) -> list[str]:
        return [o.strip() for o in self.trusted_origins.split(",") if o.strip()]

    def validate_runtime(self) -> None:
        """Fail closed: never run without strong secrets."""
        if not self.app_secret_key or len(self.app_secret_key) < 32:
            raise RuntimeError("app_secret_key must be set to a random value of at least 32 characters")
        if self.app_env == "production":
            if not self.cookie_secure:
                raise RuntimeError("cookie_secure must be true in production")
            if not self.public_origin.startswith("https://"):
                raise RuntimeError("public_origin must be https in production")
            if not self.vapid_public_key or not self.vapid_private_key:
                raise RuntimeError("VAPID keys are required in production")
            if self.webhook_allow_private:
                raise RuntimeError("webhook_allow_private must be false in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

# Convenience for scripts/tests.
if os.environ.get("DV_ENV_FILE"):  # pragma: no cover - optional override
    settings = Settings(_env_file=os.environ["DV_ENV_FILE"])

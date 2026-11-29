from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Scan2Go"
    environment: str = "development"
    debug: bool = False
    public_base_url: str = "http://localhost:8000"

    database_url: str = f"sqlite:///{(BASE_DIR / 'scan2go.db').as_posix()}"

    secret_key: str = "dev-only-insecure-key-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 30
    cors_origins: str = "http://localhost:8000"

    exit_token_ttl_seconds: int = 180
    payment_verify_interval_seconds: int = 20
    payment_verify_max_attempts: int = 30
    rate_limit_auth_per_minute: int = 10
    login_lockout_attempts: int = 5
    login_lockout_window_seconds: int = 600
    seed_on_startup: bool = True

    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    payment_gateway: str = "simulated"

    google_client_id: str = ""
    apple_client_id: str = ""
    apple_client_secret: str = ""

    storage_dir: Path = BASE_DIR / "storage"

    max_logo_bytes: int = 2 * 1024 * 1024

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id)

    @property
    def apple_enabled(self) -> bool:
        return bool(self.apple_client_id)

    @field_validator("database_url")
    @classmethod
    def _norm_db_url(cls, v: str) -> str:
        v = v.strip()
        if v.startswith("sqlite:///"):
            raw = v[len("sqlite:///"):]
            if raw and raw != ":memory:":
                p = Path(raw)
                if not p.is_absolute():
                    p = BASE_DIR / raw
                p.parent.mkdir(parents=True, exist_ok=True)
                return f"sqlite:///{p.as_posix()}"
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def razorpay_enabled(self) -> bool:
        return bool(self.razorpay_key_id and self.razorpay_key_secret)

    @property
    def bills_dir(self) -> Path:
        return self.storage_dir / "bills"

    @property
    def logos_dir(self) -> Path:
        return self.storage_dir / "logos"

    def ensure_dirs(self) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.bills_dir.mkdir(parents=True, exist_ok=True)
        self.logos_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s


def new_secret(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


settings = get_settings()
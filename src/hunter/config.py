from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        env_ignore_empty=True,
    )

    bot_token: str = Field(default="", validation_alias="BOT_TOKEN")
    admin_ids: str = Field(default="", validation_alias="ADMIN_IDS")
    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/hunter.db",
        validation_alias="DATABASE_URL",
    )
    database_ssl: bool = Field(default=False, validation_alias="DATABASE_SSL")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    fragment_base_url: str = Field(
        default="https://fragment.com", validation_alias="FRAGMENT_BASE_URL"
    )
    fragment_poll_interval: int = Field(default=45, validation_alias="FRAGMENT_POLL_INTERVAL")
    fragment_enrich_limit: int = Field(default=20, validation_alias="FRAGMENT_ENRICH_LIMIT")
    mrkt_api_base: str = Field(
        default="https://api.tgmrkt.io/api/v1", validation_alias="MRKT_API_BASE"
    )
    mrkt_poll_interval: int = Field(default=30, validation_alias="MRKT_POLL_INTERVAL")
    mrkt_auth_token: str = Field(default="", validation_alias="MRKT_AUTH_TOKEN")
    mrkt_init_data: str = Field(default="", validation_alias="MRKT_INIT_DATA")
    telegram_api_id: int = Field(default=0, validation_alias="TELEGRAM_API_ID")
    telegram_api_hash: str = Field(default="", validation_alias="TELEGRAM_API_HASH")
    telegram_session: str = Field(default="", validation_alias="TELEGRAM_SESSION")
    proxy_url: str = Field(default="", validation_alias="PROXY_URL")

    default_min_discount: float = Field(default=0.15, validation_alias="DEFAULT_MIN_DISCOUNT")
    default_max_price: float = Field(default=0.0, validation_alias="DEFAULT_MAX_PRICE")
    ton_usd_rate: float = Field(default=0.0, validation_alias="TON_USD_RATE")
    funpay_url: str = Field(default="", validation_alias="FUNPAY_URL")
    support_contact: str = Field(default="", validation_alias="SUPPORT_CONTACT")
    alert_cooldown_hours: int = Field(default=6, validation_alias="ALERT_COOLDOWN_HOURS")
    max_alerts_per_minute: int = Field(default=18, validation_alias="MAX_ALERTS_PER_MINUTE")

    data_dir: Path = Field(default=Path("data"), validation_alias="DATA_DIR")

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        value = value.strip()
        if value.startswith("postgres://"):
            return "postgresql+asyncpg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+asyncpg://" + value.removeprefix("postgresql://")
        if value.startswith("sqlite://") and not value.startswith("sqlite+aiosqlite://"):
            return "sqlite+aiosqlite://" + value.removeprefix("sqlite://")
        return value

    @property
    def admin_id_set(self) -> set[int]:
        result: set[int] = set()
        for raw in self.admin_ids.replace(";", ",").split(","):
            raw = raw.strip()
            if raw.isdigit():
                result.add(int(raw))
        return result

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token)

    def ensure_data_dir(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()

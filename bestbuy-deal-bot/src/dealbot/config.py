"""Runtime configuration. Every secret arrives from the environment, never the repo."""
from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DEALBOT_", env_file=".env", extra="ignore")

    # --- storage -----------------------------------------------------------
    data_dir: Path = Path("/data")
    watchlist_path: Path = Path("watchlist.yml")

    # --- price source ------------------------------------------------------
    # Key from https://developer.bestbuy.com/ — the sanctioned way to read prices.
    bestbuy_api_key: str = ""
    poll_seconds: int = 180
    poll_jitter_seconds: int = 45

    # --- notification ------------------------------------------------------
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    ntfy_topic: str = ""
    ntfy_server: str = "https://ntfy.sh"

    # --- approval / server -------------------------------------------------
    public_base_url: str = "http://localhost:8080"
    approval_secret: str = Field(default="", description="HMAC key for approval tokens")
    approval_ttl_seconds: int = 900
    host: str = "0.0.0.0"
    port: int = 8080

    # --- checkout ----------------------------------------------------------
    checkout_enabled: bool = False
    # Hard ceiling. A deal above this is alert-only, no matter what you approve.
    max_order_total: float = 2500.0
    # Stop before the final "Place Your Order" click and send a screenshot instead.
    dry_run_checkout: bool = True
    bestbuy_email: str = ""
    bestbuy_password: str = ""
    card_cvv: str = ""
    browser_profile_dir: Path = Path("/data/browser-profile")
    checkout_timeout_seconds: int = 240

    @property
    def db_path(self) -> Path:
        return self.data_dir / "dealbot.sqlite3"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.data_dir.mkdir(parents=True, exist_ok=True)
    return _settings

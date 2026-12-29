from datetime import tzinfo
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    App config loaded from environment / .env.
    pydantic-settings reads .env automatically when model_config points at it.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str
    app_timezone: str = "America/New_York"

    auth_cookie_mode: Literal["secure", "local"] = "secure"
    auth_public_origin: str = "https://localhost"
    auth_google_client_id: str = ""
    auth_google_client_secret: SecretStr = SecretStr("")
    auth_google_issuer: Literal["https://accounts.google.com", "accounts.google.com"] = (
        "https://accounts.google.com"
    )
    auth_google_subject: str = Field(default="", max_length=255)
    auth_session_seconds: int = Field(default=28_800, ge=60, le=604_800)

    @model_validator(mode="after")
    def validate_public_origin(self) -> "Settings":
        origin = urlsplit(self.auth_public_origin)
        if (
            not origin.hostname
            or origin.username is not None
            or origin.path
            or origin.query
            or origin.fragment
            or self.auth_public_origin != f"{origin.scheme}://{origin.netloc}"
        ):
            raise ValueError("AUTH_PUBLIC_ORIGIN must be an exact HTTP(S) origin")
        if self.auth_cookie_mode == "local":
            if origin.scheme != "http" or origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Local authentication cookies require a loopback HTTP origin")
        elif origin.scheme != "https":
            raise ValueError("Secure authentication cookies require an HTTPS origin")
        return self

    @property
    def auth_configured(self) -> bool:
        return bool(
            self.auth_google_client_id
            and self.auth_google_client_secret.get_secret_value()
            and self.auth_google_subject
        )

    # Google Calendar (optional)
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_refresh_token: str | None = None

    # Claude & ElevenLabs (optional, for debrief)
    claude_api_key: str | None = None
    elevenlabs_api_key: str | None = None

    # Gmail SMTP (optional, for weekly debrief email)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None

    # Web push (optional, Build Plan 3). Generate once with
    # scripts/generate_vapid_keys.py and set in Railway. The private key signs
    # every push; it must never reach the database, a log or the browser.
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str | None = None  # "mailto:you@example.com"

    @property
    def tz(self) -> tzinfo:
        return ZoneInfo(self.app_timezone)

    @property
    def google_calendar_enabled(self) -> bool:
        return all([self.google_client_id, self.google_client_secret, self.google_refresh_token])

    @property
    def debrief_enabled(self) -> bool:
        return bool(self.claude_api_key and self.elevenlabs_api_key)

    @property
    def push_enabled(self) -> bool:
        return all([self.vapid_public_key, self.vapid_private_key, self.vapid_subject])

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_user and self.smtp_password)


# Module-level singleton: env vars do not change between requests, and pydantic
# validation is not free, so parsing once at import beats parsing per call.
settings = Settings()

"""Environment-backed application configuration."""

from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated runtime settings for one aggregation-service process."""

    model_config = SettingsConfigDict(
        env_prefix="HAA_",
        case_sensitive=False,
        extra="ignore",
    )

    db_path: Path = Path("data/data.sqlite")
    timezone: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        """Require an IANA zone that can actually be loaded on this system.

        Resolving ``ZoneInfo`` during settings construction turns missing
        time-zone data into a startup error instead of a failure during ingest.
        """

        if not value or value != value.strip():
            raise ValueError("timezone must be a non-empty IANA identifier")
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA identifier") from exc
        return value


def load_settings() -> Settings:
    """Load settings from the process environment."""

    return Settings()  # type: ignore[call-arg]

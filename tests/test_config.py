"""Configuration validation tests."""

import pytest
from pydantic import ValidationError

from aggregation_service.config import Settings


def test_settings_accept_valid_runtime_configuration() -> None:
    settings = Settings(
        database_url="postgresql://aggregation:secret@db:5432/aggregation",
        timezone="America/Los_Angeles",
        latitude=37.7749,
        longitude=-122.4194,
    )

    assert settings.database_url == "postgresql://aggregation:secret@db:5432/aggregation"
    assert settings.timezone == "America/Los_Angeles"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("database_url", "sqlite:///data.sqlite"),
        ("timezone", "Not/AZone"),
        ("latitude", 90.1),
        ("longitude", -180.1),
    ],
)
def test_settings_reject_invalid_values(field: str, value: object) -> None:
    values: dict[str, object] = {
        "database_url": "postgresql://aggregation:secret@db:5432/aggregation",
        "timezone": "UTC",
        "latitude": 0,
        "longitude": 0,
    }
    values[field] = value

    with pytest.raises(ValidationError):
        Settings(**values)  # type: ignore[arg-type]


def test_settings_require_database_and_location(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "HAA_DATABASE_URL",
        "HAA_TIMEZONE",
        "HAA_LATITUDE",
        "HAA_LONGITUDE",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]

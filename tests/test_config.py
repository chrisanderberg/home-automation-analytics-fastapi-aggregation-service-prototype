"""Configuration validation tests."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from aggregation_service.config import Settings


def test_settings_accept_valid_runtime_configuration(tmp_path: Path) -> None:
    settings = Settings(
        db_path=tmp_path / "service.sqlite",
        timezone="America/Los_Angeles",
        latitude=37.7749,
        longitude=-122.4194,
    )

    assert settings.db_path == tmp_path / "service.sqlite"
    assert settings.timezone == "America/Los_Angeles"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("timezone", "Not/AZone"),
        ("latitude", 90.1),
        ("longitude", -180.1),
    ],
)
def test_settings_reject_invalid_location(field: str, value: object) -> None:
    values: dict[str, object] = {
        "timezone": "UTC",
        "latitude": 0,
        "longitude": 0,
    }
    values[field] = value

    with pytest.raises(ValidationError):
        Settings(**values)  # type: ignore[arg-type]


def test_settings_require_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HAA_TIMEZONE", raising=False)
    monkeypatch.delenv("HAA_LATITUDE", raising=False)
    monkeypatch.delenv("HAA_LONGITUDE", raising=False)

    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]

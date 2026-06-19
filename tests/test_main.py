"""Application factory smoke tests."""

from pathlib import Path

from fastapi.testclient import TestClient

from aggregation_service.config import Settings
from aggregation_service.main import create_app


def make_settings(tmp_path: Path) -> Settings:
    """Build a complete process configuration rooted in temporary storage."""

    return Settings(
        db_path=tmp_path / "nested" / "service.sqlite",
        timezone="UTC",
        latitude=0,
        longitude=0,
    )


def test_application_starts_and_prepares_database(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app):
        assert app.state.settings is settings

    assert settings.db_path.is_file()


def test_application_has_no_business_routes_yet(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path))
    business_paths: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        if path and not path.startswith(("/docs", "/redoc", "/openapi.json")):
            business_paths.add(path)

    assert business_paths == set()

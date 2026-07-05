"""Application factory smoke tests."""

from fastapi.testclient import TestClient

from aggregation_service.config import Settings
from aggregation_service.main import create_app


def make_settings(database_url: str) -> Settings:
    """Build complete process configuration for PostgreSQL."""

    return Settings(
        database_url=database_url,
        timezone="UTC",
        latitude=0,
        longitude=0,
    )


def test_application_starts_with_migrated_database(database_url: str) -> None:
    settings = make_settings(database_url)
    app = create_app(settings)

    with TestClient(app):
        assert app.state.settings is settings
        assert app.state.store.database_url == database_url


def test_application_has_only_approved_business_routes(database_url: str) -> None:
    app = create_app(make_settings(database_url))
    business_paths = set(app.openapi()["paths"])

    assert business_paths == {
        "/controls",
        "/holding-intervals/{control_id}/{model_id}",
        "/transitions/{control_id}/{model_id}",
        "/data/{control_id}/{model_id}/data.csv",
    }

"""PostgreSQL test database lifecycle and isolation."""

import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

import psycopg
import pytest
from alembic import command
from alembic.config import Config

DEFAULT_TEST_DATABASE_URL = "postgresql://aggregation:aggregation@127.0.0.1:54329/aggregation_test"


@pytest.fixture(scope="session")
def database_url() -> str:
    """Migrate and return the dedicated PostgreSQL test database."""

    url = os.environ.get("HAA_TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    parsed = urlparse(url)
    database_name = parsed.path.removeprefix("/")
    if parsed.scheme not in {"postgresql", "postgresql+psycopg"} or not parsed.hostname:
        raise RuntimeError("HAA_TEST_DATABASE_URL must be a valid PostgreSQL URL")
    if database_name != "aggregation_test":
        raise RuntimeError("refusing to clean a database not named aggregation_test")

    repository_root = Path(__file__).resolve().parent.parent
    alembic_config = Config(repository_root / "alembic.ini")
    alembic_config.set_main_option("script_location", str(repository_root / "migrations"))
    previous = os.environ.get("HAA_DATABASE_URL")
    os.environ["HAA_DATABASE_URL"] = url
    try:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "head")
    finally:
        if previous is None:
            os.environ.pop("HAA_DATABASE_URL", None)
        else:
            os.environ["HAA_DATABASE_URL"] = previous
    return url


@pytest.fixture(autouse=True)
def clean_database(request: pytest.FixtureRequest) -> Iterator[None]:
    """Give every test empty canonical tables without changing the schema."""

    path = Path(request.node.path)
    if "unit" in path.parts or path.name == "test_config.py":
        yield
        return

    database_url = request.getfixturevalue("database_url")
    with psycopg.connect(database_url) as connection:
        connection.execute("TRUNCATE aggregates, models, controls")
    yield
    with psycopg.connect(database_url) as connection:
        connection.execute("TRUNCATE aggregates, models, controls")

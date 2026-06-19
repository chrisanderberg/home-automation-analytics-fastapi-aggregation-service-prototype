"""SQLite connection lifecycle tests."""

import sqlite3
from pathlib import Path

import pytest

from aggregation_service.database import connect


def test_connect_commits_successful_writes(tmp_path: Path) -> None:
    path = tmp_path / "service.sqlite"

    with connect(path) as connection:
        connection.execute("CREATE TABLE values_table (value INTEGER NOT NULL)")
        connection.execute("INSERT INTO values_table (value) VALUES (7)")

    with connect(path) as connection:
        value = connection.execute("SELECT value FROM values_table").fetchone()

    assert value == (7,)


def test_connect_rolls_back_failed_writes(tmp_path: Path) -> None:
    path = tmp_path / "service.sqlite"
    with connect(path) as connection:
        connection.execute("CREATE TABLE values_table (value INTEGER NOT NULL)")

    with pytest.raises(RuntimeError, match="stop"), connect(path) as connection:
        connection.execute("INSERT INTO values_table (value) VALUES (7)")
        raise RuntimeError("stop")

    with sqlite3.connect(path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM values_table").fetchone()

    assert count == (0,)

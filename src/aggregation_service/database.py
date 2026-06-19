"""SQLite connection and startup primitives."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def prepare_database_path(path: Path) -> None:
    """Create the database parent directory and verify SQLite can open the file."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path):
        pass


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """Open one SQLite connection with the service's required safety pragmas."""

    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

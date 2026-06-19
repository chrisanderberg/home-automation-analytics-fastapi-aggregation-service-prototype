"""Canonical SQLite schema initialization."""

import sqlite3

SCHEMA = """
-- Controls define the state cardinality needed to interpret every blob.
CREATE TABLE IF NOT EXISTS controls (
  control_id TEXT PRIMARY KEY,
  num_states INTEGER NOT NULL,
  state_labels TEXT
);

-- Models are lightweight partitions created by the first successful ingest.
CREATE TABLE IF NOT EXISTS models (
  control_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  PRIMARY KEY (control_id, model_id),
  FOREIGN KEY (control_id) REFERENCES controls(control_id) ON DELETE CASCADE
);

-- Each aggregate row owns one dense packed blob for one UTC quarter.
CREATE TABLE IF NOT EXISTS aggregates (
  control_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  quarter_index INTEGER NOT NULL,
  blob BLOB NOT NULL,
  PRIMARY KEY (control_id, model_id, quarter_index),
  FOREIGN KEY (control_id) REFERENCES controls(control_id) ON DELETE CASCADE
);
"""


def initialize_schema(connection: sqlite3.Connection) -> None:
    """Ensure a database contains the complete canonical metadata/blob schema."""

    connection.executescript(SCHEMA)

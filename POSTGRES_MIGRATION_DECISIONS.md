# PostgreSQL and Container Migration Decisions

Status: approved on 2026-06-19

This record supersedes SQLite-specific runtime decisions in
`BOOTSTRAP_DECISIONS.md` without rewriting that historical bootstrap record.

- PostgreSQL is the sole runtime database.
- The API and PostgreSQL run in separate Docker containers.
- Alembic migrations prepare the schema before the API starts.
- Psycopg 3 owns a bounded application connection pool.
- Packed aggregate rows use PostgreSQL `BYTEA`.
- Aggregate read-modify-write transactions lock rows with `FOR UPDATE` in
  sorted quarter order.
- Tests that exercise storage use a real PostgreSQL database.
- Existing SQLite files are not modified or migrated automatically.

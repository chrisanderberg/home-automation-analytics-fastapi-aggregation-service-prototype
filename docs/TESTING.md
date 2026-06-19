# Testing Guide

Run the complete local verification gate:

```bash
make test
make lint
make format-check
make typecheck
```

Tests use temporary SQLite databases and FastAPI's in-process test client.
There is no alternate server, reset endpoint, or testing-only API.

Coverage is organized by responsibility:

- `tests/unit`: one focused test module beside each blob/time responsibility.
- `tests/storage`: schema, metadata, integrity, transactions, and concurrency.
- `tests/services`: holding and transition orchestration.
- `tests/api`: strict HTTP validation and merged CSV.
- `tests/integration`: complete production-surface scenarios.

The most important assertions use exact packed counters and CSV cells, not only
status codes or row counts.

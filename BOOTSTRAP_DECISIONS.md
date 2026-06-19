# Aggregation Service Bootstrap Decisions

Status: approved on 2026-06-19

This record resolves the ASB-000 approval gate in
`.codex/workflows/aggregation-service-bootstrap.md`.

## Public API and metadata

- The public API has four business endpoints:
  - `POST /controls`
  - `POST /holding-intervals/{controlId}/{modelId}`
  - `POST /transitions/{controlId}/{modelId}`
  - `GET /data/{controlId}/{modelId}/data.csv`
- `POST /controls` is create-only and returns `201 Created` when successful.
- Creating a control that already exists returns `409 Conflict`.
- A control ID must be a non-empty string.
- `numStates` must be between 2 and 10 inclusive.
- `stateLabels` is optional. When present, it must contain exactly
  `numStates` non-empty strings.
- Control update and deletion are out of scope for this version.
- Model IDs do not require prior provisioning. The first successful holding or
  transition ingest for a known control creates the model registration
  atomically with the aggregate update.
- Invalid or failed ingest must not create a model registration.
- Exporting data for a model that has never been created returns `404`.

## Configuration

- One service-level IANA time zone, latitude, and longitude are required through
  environment-backed settings.
- Location is not stored per control.

## Ingest responses and transactions

- Successful holding and transition POST requests return `204 No Content`
  after their database transaction commits.
- One ingest request is atomic across every affected UTC quarter.
- SQLite busy/locked errors may use bounded retry. Validation, integrity, and
  corrupt-blob errors are never retried.

## CSV export

- A known control/model exports all `5 × 2016 = 10080` rows.
- Rows use canonical clock order and ascending time-of-week bucket order.
- A valid range containing no aggregate rows returns the header plus dense
  zero-valued rows.
- A one-sided `start-quarter` includes that quarter and all later stored
  quarters. A one-sided `end-quarter` includes all stored quarters through that
  quarter.

## Counters and astronomy

- Persisted `u64` counters saturate rather than wrap.
- Cross-quarter CSV merges use Python integers and therefore do not wrap.
- Solar clocks will preserve the latest Go iteration's documented formulas and
  behavior in a Python implementation, protected by golden and boundary tests.

## Tooling and errors

- Use Python 3.12, `uv`, FastAPI, Pydantic Settings, standard-library
  `sqlite3`, pytest, Ruff, and mypy.
- Error responses may use FastAPI's conventional JSON detail shape while
  preserving the contractually required HTTP status codes.

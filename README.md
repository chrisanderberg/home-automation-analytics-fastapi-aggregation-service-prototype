# Aggregation Service

This repo is one half of the current split architecture for home automation
schedule analytics.

## Development bootstrap

The service targets Python 3.12 and uses `uv`.

```bash
make sync
make test
make lint
make format-check
make typecheck
```

More detail:

- [Architecture](docs/ARCHITECTURE.md)
- [Operating guide](docs/OPERATIONS.md)
- [Reviewer guide](docs/REVIEWING.md)
- [Testing guide](docs/TESTING.md)

The easiest way to run the complete service is Docker Compose:

```bash
cp .env.example .env
# Replace the example password in .env.
docker compose up --build
```

The API is then available at `http://127.0.0.1:8000`. Compose runs the API,
PostgreSQL, and a one-shot Alembic migration service.

For local Python development, start the test database and configure a
PostgreSQL URL:

```bash
make test-db
HAA_DATABASE_URL=postgresql://aggregation:aggregation@127.0.0.1:54329/aggregation_test \
HAA_TIMEZONE=America/Los_Angeles \
HAA_LATITUDE=37.7749 \
HAA_LONGITUDE=-122.4194 \
make migrate
```

It exists to do deterministic aggregation only:
- ingest events
- bucket them across all clocks
- store canonical quarter-partitioned aggregate data in PostgreSQL
- export merged CSV data for reporting

It does not exist to do reporting, plotting, HTML generation, or browser UI.

## What problem this version solves

The project is meant to infer what users actually prefer in automated home
environments, not merely summarize what an automation rule happened to do.

The key interpretation is:
- holding time mostly reflects model behavior
- user-initiated transitions are corrective preference signals
- KDE is used to stabilize sparse weekly bucket data
- CTMC stationary distributions are used as the preference estimate

## Why this repo exists separately

The aggregation side is deterministic and storage-focused:
- ingest events
- bucket them across all clocks
- store quarter-partitioned aggregate data
- export merged CSV data

The reporting side is interpretive and analysis-focused:
- fetch CSV data
- run KDE smoothing
- run CTMC inference
- generate plots, tables, and reports

This separation exists so reporting needs do not distort the service design,
and so the service does not grow UI or report-generation concerns that belong
in Python analytics tooling.

## What is canonical

- This service is the sole writer of the canonical PostgreSQL database.
- The reporting CLI is read-only.
- The HTTP + CSV interface is the contract between the two repos.

## Core invariants

- The system always computes all five clocks in parallel:
  - `utc`
  - `local`
  - `mean_solar`
  - `apparent_solar`
  - `unequal_hours`
- Time-of-week is bucketed into 5-minute buckets.
- There are 2016 buckets per week per clock.
- Quarter boundaries are UTC calendar quarters.
- Aggregates are stored internally by quarter and exported by merging the
  selected quarters together.
- Holding values are elapsed milliseconds.
- Transition values are counts.
- Only user-initiated transitions are recorded as transitions.

## API and timestamp contract

The service exposes:
- `POST /controls`
- `POST /holding-intervals/{controlId}/{modelId}`
- `POST /transitions/{controlId}/{modelId}`
- `GET /data/{controlId}/{modelId}/data.csv`

Timestamp inputs use ISO 8601 strings with:
- millisecond precision
- an explicit timezone offset or `Z`

The API does not accept epoch-millisecond timestamps.

## CSV contract

The CSV export returns one row per `(clock, tow_bucket)` after summing the
selected quarters together.

The columns are:
- `clock`
- `tow_bucket`
- `state_0_holding_ms` through `state_{N-1}_holding_ms`
- `transition_i_to_j_count` for all `i != j`

`tow_bucket` is part of the contract and uses values like:
- `Mon 00:00-00:05`
- `Wed 13:50-13:55`

## Control metadata scope

For this version, control metadata only needs:
- `controlId`
- `numStates`
- optional `stateLabels`

This version does not need UI-oriented control metadata such as `control_type`.

Controls are created through the create-only `POST /controls` endpoint. Model
IDs do not need separate provisioning; the first successful ingest for a known
control registers the model implicitly.

## HTTP status contract

- Successful control creation: `201 Created`
- Successful holding/transition ingest: `204 No Content`
- Malformed or invalid input: `400 Bad Request`
- Unknown control/model: `404 Not Found`
- Duplicate control: `409 Conflict`

## What is intentionally not part of this version

This service should not implement:
- graphical UI
- HTML report rendering
- snapshot export
- a testing-only API
- KDE or CTMC logic

## Implementation warning

The packed aggregate blob model and quarter-index storage model are settled for
this version. Do not casually redesign them.

Also do not reintroduce older patterns that this version is explicitly moving
away from:
- snapshot handoff workflows
- browser/dashboard work in the aggregation service
- alternate internal-only testing APIs

## Spec files

- `shared-contract-spec.md`
- `aggregation-service-spec.md`

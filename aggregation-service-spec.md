# Aggregation Service Spec

## Goal

Build a FastAPI service that ingests home-automation control behavior,
maintains canonical aggregated data in PostgreSQL, and exposes a small HTTP API for
writing events and exporting merged CSV data.

This service is not a dashboard, plotting tool, or report generator.

## Tech stack

- Python
- FastAPI
- PostgreSQL

## Core responsibility boundary

The service is responsible for:
- owning the canonical PostgreSQL database
- creating control metadata through the public API
- registering model IDs implicitly during successful ingest
- validating and ingesting holding intervals
- validating and ingesting transitions
- splitting intervals by UTC quarter
- bucketing data across all clocks and time-of-week buckets
- updating packed aggregate blobs
- exporting merged CSV data across selected quarters

Holding time is recorded as elapsed milliseconds derived from the interval
between `startTime` and `endTime`.

The service is not responsible for:
- KDE smoothing
- CTMC inference
- plotting
- HTML generation
- report generation
- snapshot export
- graphical UI
- a secondary testing API

## Database schema

The service stores canonical control metadata, model registrations, and
quarter-partitioned aggregate blobs in PostgreSQL.

```sql
CREATE TABLE IF NOT EXISTS controls (
  control_id TEXT PRIMARY KEY,
  num_states INTEGER NOT NULL,
  state_labels TEXT
);

CREATE TABLE IF NOT EXISTS models (
  control_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  PRIMARY KEY (control_id, model_id),
  FOREIGN KEY (control_id) REFERENCES controls(control_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS aggregates (
  control_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  quarter_index INTEGER NOT NULL,
  blob BLOB NOT NULL,
  PRIMARY KEY (control_id, model_id, quarter_index),
  FOREIGN KEY (control_id) REFERENCES controls(control_id) ON DELETE CASCADE
);
```

## Aggregate blob rules

Each row in `aggregates` stores one packed `blob` for one
`(control_id, model_id, quarter_index)`.

The blob packs:
- all five clocks are inside the blob
- all weekly buckets are inside the blob
- all state holding counters are inside the blob
- all non-self transition counters are inside the blob

All holding counters store elapsed milliseconds. All transition counters store
counts.

## Quarter representation

- Internal quarter storage uses a monotonic `quarter_index` representation.
- External API quarter filters use `YYYY-QN`.
- The service translates `YYYY-QN` query params to the internal
  `quarter_index` range.

## API schema

### `POST /controls`

Request body:

```json
{
  "controlId": "living-room-light",
  "numStates": 3,
  "stateLabels": ["off", "dim", "bright"]
}
```

Validation:
- strict JSON
- reject unknown fields
- `controlId` must be a non-empty string
- `numStates` must be between 2 and 10 inclusive
- `stateLabels` is optional
- when present, `stateLabels` must contain exactly `numStates` non-empty
  strings

Behavior:
- create-only
- successful creation returns `201 Created`
- an existing `controlId` returns `409 Conflict`
- control update and deletion are not part of this version

### `POST /holding-intervals/{controlId}/{modelId}`

Request body:

```json
{
  "state": 2,
  "startTime": "2025-01-01T00:00:00.000-08:00",
  "endTime": "2025-01-01T00:05:00.000-08:00"
}
```

Validation:
- strict JSON
- reject unknown fields
- `state` must be valid for the control
- `startTime < endTime`
- `startTime` and `endTime` must be ISO 8601 strings with millisecond
  precision and an explicit timezone offset or `Z`

Behavior:
- the control must already exist
- the model is created implicitly on the first successful ingest
- failed validation or persistence must not create the model
- successful committed ingest returns `204 No Content`

### `POST /transitions/{controlId}/{modelId}`

Request body:

```json
{
  "fromState": 2,
  "toState": 4,
  "timestamp": "2025-01-01T00:02:00.000-08:00"
}
```

Validation:
- strict JSON
- reject unknown fields
- `fromState` and `toState` must be valid for the control
- `fromState != toState`
- `timestamp` must be an ISO 8601 string with millisecond precision and an
  explicit timezone offset or `Z`

Behavior:
- the control must already exist
- the model is created implicitly on the first successful ingest
- failed validation or persistence must not create the model
- successful committed ingest returns `204 No Content`

### `GET /data/{controlId}/{modelId}/data.csv`

Optional query params:
- `start-quarter`
- `end-quarter`

Behavior:
- if both are omitted, aggregate across all stored quarters
- if one or both are present, aggregate across the inclusive selected quarter
  range
- return one merged CSV dataset, not a per-quarter breakdown
- a one-sided `start-quarter` includes that quarter onward
- a one-sided `end-quarter` includes all quarters through that quarter
- return all 10080 `(clock, tow_bucket)` rows in canonical clock order and
  ascending bucket order, including zero-valued rows
- a valid selected range with no aggregate rows returns the header and dense
  zero-valued rows

## CSV schema

One row per `(clock, tow_bucket)`.

Columns:
- `clock`
- `tow_bucket`
- `state_0_holding_ms` through `state_{N-1}_holding_ms`
- `transition_i_to_j_count` for all `i != j`

Example:

```text
clock,tow_bucket,state_0_holding_ms,state_1_holding_ms,state_2_holding_ms,transition_0_to_1_count,transition_0_to_2_count,transition_1_to_0_count,transition_1_to_2_count,transition_2_to_0_count,transition_2_to_1_count
local,Mon 00:00-00:05,120000,180000,0,0,0,1,0,0,0
utc,Wed 13:50-13:55,60000,240000,0,0,0,0,1,0,0
```

## Error handling

- malformed JSON returns `400`
- invalid state indexes return `400`
- self transitions return `400`
- malformed quarter filters return `400`
- unknown control returns `404`
- exporting an implicitly registered model that does not exist returns `404`
- creating an existing control returns `409`

## Test expectations

The service should be tested through its main API surface.

Required test coverage:
- quarter parsing and quarter-range selection
- blob indexing and aggregation updates
- holding ingest validation
- transition ingest validation
- merged CSV export correctness

Do not introduce a second test-only API.

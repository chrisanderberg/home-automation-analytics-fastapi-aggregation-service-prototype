# Shared Contract Spec

## Purpose

This document defines the contract between the aggregation service and the
reporting CLI.

The aggregation service is the sole writer of canonical schedule analytics
data. The reporting CLI is a read-only client that fetches aggregated CSV data
and turns it into plots, tables, and reports.

## Stable identifiers

- `controlId`: stable identifier for one control
- `modelId`: stable identifier for one model associated with a control

## Quarter semantics

- Aggregates are stored internally by UTC quarter.
- Quarters are addressed externally as `YYYY-QN`.
- `start-quarter` and `end-quarter` are inclusive.
- If both are omitted, all available quarters are included.
- Exported CSV merges all selected quarters into one dataset before it is
  returned.
- Holding time is recorded and exported in elapsed milliseconds.

## HTTP API

- `POST /controls`
- `POST /holding-intervals/{controlId}/{modelId}`
- `POST /transitions/{controlId}/{modelId}`
- `GET /data/{controlId}/{modelId}/data.csv`

## Control request schema

```json
{
  "controlId": "living-room-light",
  "numStates": 3,
  "stateLabels": ["off", "dim", "bright"]
}
```

Validation and behavior:
- `controlId` must be a non-empty string
- `numStates` must be between 2 and 10 inclusive
- `stateLabels` is optional
- when present, `stateLabels` must contain exactly `numStates` non-empty
  strings
- control creation is create-only
- successful creation returns `201 Created`
- an existing `controlId` returns `409 Conflict`

## Holding request schema

```json
{
  "state": 2,
  "startTime": "2025-01-01T00:00:00.000-08:00",
  "endTime": "2025-01-01T00:05:00.000-08:00"
}
```

Validation rules:
- `startTime < endTime`
- both timestamps must be ISO 8601 strings with millisecond precision and an
  explicit timezone offset or `Z`
- `state` must be a valid state index for the control
- the control must already exist
- the model is registered implicitly by the first successful ingest
- invalid or failed ingest must not register the model
- successful committed ingest returns `204 No Content`

## Transition request schema

```json
{
  "fromState": 2,
  "toState": 4,
  "timestamp": "2025-01-01T00:02:00.000-08:00"
}
```

Validation rules:
- `fromState != toState`
- both states must be valid state indexes for the control
- `timestamp` must be an ISO 8601 string with millisecond precision and an
  explicit timezone offset or `Z`
- the control must already exist
- the model is registered implicitly by the first successful ingest
- invalid or failed ingest must not register the model
- successful committed ingest returns `204 No Content`

## CSV export request schema

Example:

`GET /data/{controlId}/{modelId}/data.csv?start-quarter=2025-Q1&end-quarter=2025-Q4`

Query params:
- `start-quarter` optional
- `end-quarter` optional

Validation rules:
- no params means all quarters
- `start-quarter` alone means that quarter onward
- `end-quarter` alone means all quarters through that quarter
- invalid quarter format returns `400`
- `start-quarter > end-quarter` returns `400`
- unknown control or model returns `404`

## CSV schema

The export contains one row per `(clock, tow_bucket)` after summing the
selected quarters together.

The export is dense: it contains all 10080 rows in canonical clock order and
ascending bucket order, including zero-valued rows. A valid range with no
aggregate rows returns the header and dense zero-valued rows.

Columns:
- `clock`
- `tow_bucket`
- `state_0_holding_ms` through `state_{N-1}_holding_ms`
- `transition_i_to_j_count` for all `i != j`

Column semantics:
- `state_*_holding_ms` values are elapsed milliseconds summed across the
  selected quarters
- `transition_*_count` values are transition counts summed across the selected
  quarters

Example:

```text
clock,tow_bucket,state_0_holding_ms,state_1_holding_ms,state_2_holding_ms,transition_0_to_1_count,transition_0_to_2_count,transition_1_to_0_count,transition_1_to_2_count,transition_2_to_0_count,transition_2_to_1_count
local,Mon 00:00-00:05,120000,180000,0,0,0,1,0,0,0
utc,Wed 13:50-13:55,60000,240000,0,0,0,0,1,0,0
```

## Clock values

- `utc`
- `local`
- `mean_solar`
- `apparent_solar`
- `unequal_hours`

## `tow_bucket` format

Examples:
- `Mon 00:00-00:05`
- `Wed 13:50-13:55`

This exact format is part of the contract.

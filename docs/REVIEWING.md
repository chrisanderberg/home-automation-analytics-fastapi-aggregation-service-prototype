# Reviewer Guide

This guide gives a human reviewer the shortest path from the HTTP contract to
the packed bytes stored in PostgreSQL.

## Recommended reading order

1. `aggregation-service-spec.md` and `shared-contract-spec.md` define the
   external behavior.
2. `src/aggregation_service/api/routes.py` shows where each request enters.
3. `src/aggregation_service/services/` shows what each use case asks the domain
   and storage layers to do.
4. `src/aggregation_service/storage/store.py` owns transaction boundaries and
   canonical persistence.
5. `src/aggregation_service/domain/` defines the packed data shape and clock
   projections.
6. `tests/integration/test_end_to_end.py` proves the complete production flow.

## Data flow

```mermaid
flowchart LR
    Client["HTTP client"] --> Routes["FastAPI routes"]
    Routes --> Services["Holding, transition, and export services"]
    Services --> Quarters["UTC quarter ownership"]
    Services --> Clocks["UTC, local, and solar projections"]
    Services --> Store["Atomic aggregate store"]
    Store --> Blob["Packed quarter blob"]
    Store --> Export["Dense merged CSV"]
    Export --> Client
```

Holding requests may touch several quarter blobs. One request still commits as
a single database transaction. Transition requests touch one quarter. Export is
read-only and merges selected quarters before producing CSV.

## Package responsibilities

| Area | Responsibility |
|---|---|
| `api/routes.py` | Exact public paths, request fields, status codes, and response types |
| `api/errors.py` | Translation from framework/domain failures to the HTTP contract |
| `services/holding.py` | Projecting elapsed dwell time onto quarters and clocks |
| `services/transition.py` | Projecting one directed user correction onto clocks |
| `services/export.py` | Building the dense reporting dataset |
| `storage/store.py` | Metadata, implicit models, atomic mutations, integrity checks |
| `domain/blob.py` | Packed counter shape, indexes, encoding, and saturation |
| `domain/timestamps.py` | Strict timestamp grammar and millisecond instants |
| `domain/quarters.py` | UTC quarter labels, indexes, and interval ownership |
| `domain/buckets.py` | Weekly grid plus UTC/local bucket allocation |
| `domain/solar.py` | Mean solar, apparent solar, and unequal-hour projections |

## Invariant reference

| Concept | Rule | Implementation | Primary proof |
|---|---|---|---|
| State count | 2 through 10 | `domain/blob.py` | `tests/unit/test_blob.py` |
| Clock order | UTC, local, mean solar, apparent solar, unequal hours | `domain/buckets.py` | `tests/unit/test_buckets.py` |
| Weekly grid | 2016 Monday-based five-minute buckets | `domain/buckets.py` | `tests/unit/test_buckets.py` |
| Quarter ownership | UTC calendar quarters, half-open intervals | `domain/quarters.py` | `tests/unit/test_quarters.py` |
| Timestamp input | Exactly milliseconds plus `Z` or explicit offset | `domain/timestamps.py` | `tests/unit/test_timestamps.py` |
| Blob encoding | Little-endian unsigned 64-bit counters | `domain/blob.py` | `tests/unit/test_blob.py` |
| Holding values | Real elapsed milliseconds | `services/holding.py` | `tests/services/test_holding.py` |
| Transition values | Directed user-transition counts | `services/transition.py` | `tests/services/test_transition.py` |
| Counter overflow | Persisted counters saturate | `domain/blob.py` | `tests/unit/test_blob.py` |
| Request atomicity | All affected quarter writes commit together | `storage/store.py` | `tests/storage/test_store.py` |
| Model registration | First successful ingest creates the model | `storage/store.py` | API and storage tests |
| CSV shape | Header plus 10080 canonical rows | `services/export.py` | `tests/api/test_export.py` |

## Review checkpoints

- Start with the integration test to see the intended story in one place.
- Confirm service methods validate before calling `mutate_aggregates`.
- Confirm storage reads always construct `AggregateBlob`, which validates
  persisted length.
- Treat clock index order, transition index compaction, and CSV column order as
  contract-sensitive code.
- Use `make test`, `make lint`, `make format-check`, and `make typecheck` before
  approving changes.

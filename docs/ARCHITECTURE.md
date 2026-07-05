# Aggregation Service Architecture

The service is the sole writer of canonical schedule aggregates. Its public
boundary is four HTTP endpoints; its downstream boundary is merged CSV.

## Request flow

1. FastAPI validates strict JSON and maps contract errors.
2. Holding and transition services validate domain state.
3. Quarter, civil-bucket, and solar modules project the event.
4. The storage layer borrows one pooled PostgreSQL connection and starts a
   transaction.
5. Aggregate rows are acquired in sorted quarter order and locked with
   `SELECT ... FOR UPDATE`.
6. The model registration and every affected aggregate blob are committed
   together.
7. CSV reads selected quarter blobs, validates their shape, merges counters
   using Python integers, and emits a dense dataset.

## Canonical invariants

- Five clocks in order: UTC, local, mean solar, apparent solar, unequal hours.
- 2016 Monday-based five-minute buckets per clock.
- Quarter index: `(UTC year - 1970) * 4 + quarter offset`.
- Blob length: `num_states² * 10080 * 8` bytes.
- Values are little-endian unsigned 64-bit counters.
- Holding counters saturate and store elapsed milliseconds.
- Transition counters saturate and store directed non-self counts.
- Exported cross-quarter sums do not wrap.

Raw events are not persisted. Snapshots, reporting analytics, UI, KDE, and CTMC
inference are outside this repository.

The deployment stack has separate API and PostgreSQL containers. Alembic owns
schema upgrades; application startup verifies that the migrated tables exist
and opens a bounded Psycopg connection pool.

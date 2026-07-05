# Docker and PostgreSQL Migration Workflow

Status: approved for execution
Repository: `aggregation-service`
Workflow ID prefix: `DPM`
Execution state: completed

This is a new workflow. The completed
`aggregation-service-bootstrap.md` workflow remains unchanged as historical
evidence.

## Goal

Run the aggregation API and its canonical PostgreSQL database as separate
Docker Compose services while preserving the existing HTTP, CSV, clock,
quarter, and packed-blob contracts.

## Decisions

- PostgreSQL is the sole runtime backend after this migration.
- Compose owns separate `api` and `db` services plus a one-shot `migrate`
  service.
- Psycopg 3 provides a bounded connection pool.
- Alembic owns schema creation and upgrades; API startup only verifies access.
- Aggregate read-modify-write operations lock rows with `FOR UPDATE` in sorted
  quarter order.
- Tests that touch storage run against real PostgreSQL.
- The API image runs as a non-root user.
- Existing SQLite data is never changed or deleted automatically. A legacy data
  transfer is a separate, explicitly approved cutover task.

## Features

| ID | Feature | Status |
|---|---|---|
| DPM-000 | Workflow, decisions, and baseline | completed |
| DPM-001 | PostgreSQL dependencies, settings, and Alembic schema | completed |
| DPM-002 | Pooled PostgreSQL storage and transaction semantics | completed |
| DPM-003 | PostgreSQL-backed tests and concurrency verification | completed |
| DPM-004 | Dockerfile, Compose stack, and environment template | completed |
| DPM-005 | GitHub Actions CI | completed |
| DPM-006 | Active documentation reconciliation | completed |
| DPM-007 | CodeRabbit review and final integration | completed |

## Acceptance criteria

- `docker compose up --build` migrates a fresh database and starts the API.
- PostgreSQL data persists through container recreation.
- Migrations are repeatable and create the canonical three-table schema using
  `BYTEA` for aggregate blobs.
- One ingest request remains atomic across all affected quarters.
- Concurrent writers cannot lose packed-blob updates.
- Failed ingest rolls back model registration and every aggregate mutation.
- The existing four business endpoints and dense CSV output remain unchanged.
- Tests, Ruff, formatting, strict mypy, image build, and Compose smoke checks
  pass.
- CI verifies PostgreSQL behavior and image construction.
- CodeRabbit reviews every implementation feature and the integrated result;
  all critical and major issues are resolved.

## Execution loop

For every feature:

`inspect → implement → targeted tests → regression tests → CodeRabbit review →
fix → retest/re-review → commit → record evidence`

Never run a real SQLite-to-PostgreSQL cutover, delete a database/volume, push,
open a pull request, deploy, or edit another repository without explicit owner
approval.

## Final verification

1. Confirm the completed bootstrap workflow is unchanged.
2. Apply migrations to a fresh PostgreSQL database.
3. Run all tests and quality gates.
4. Build the production image and validate Compose.
5. Start a clean stack and exercise control creation, cross-quarter ingest,
   transition ingest, and exact CSV export.
6. Verify rollback, concurrent updates, and persistence after recreation.
7. Search for stale active SQLite assumptions and accidental secrets.
8. Run final CodeRabbit review and record its results.

## Evidence

- PostgreSQL 17.5 test container became healthy.
- Alembic downgrade/upgrade and schema introspection passed.
- 122 tests passed against PostgreSQL.
- Ruff lint and format checks passed.
- Strict mypy passed.
- Production image built successfully.
- Compose migration and API health checks passed from a fresh named volume.
- HTTP smoke verification created a control, ingested a cross-quarter holding
  interval and transition, and exported 10080 exact dense rows.
- API container ran as non-root `appuser`.
- Recreating the API/migration containers preserved byte-identical CSV output.
- Initial CodeRabbit review raised one major and three minor issues; all were
  fixed and retested. Its rerun raised one configuration-error issue, which was
  fixed before final review.
- Final integrated CodeRabbit review raised 0 issues.

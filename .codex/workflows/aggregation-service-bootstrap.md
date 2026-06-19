# Aggregation Service Bootstrap Workflow

Status: approved for execution
Repository: `aggregation-service`
Workflow ID prefix: `ASB`
Execution state: planning only; no implementation has begun

## 1. Goal and scope

### Intended outcome

Build the first complete version of the Python/FastAPI aggregation service
defined by the local `aggregation-service-spec.md` and
`shared-contract-spec.md`. The completed service will:

- own the canonical SQLite database;
- validate and ingest holding intervals and user-initiated transitions;
- project each accepted event onto all five clock representations;
- store dense quarter-partitioned packed aggregate blobs;
- expose the four specified HTTP endpoints;
- export one merged CSV dataset for an inclusive quarter range; and
- contain enough tests and local documentation for later work to proceed
  without reconstructing behavior from older repositories.

### In scope

- Python project bootstrap, dependency management, source/test layout, linting,
  typing, and test commands.
- A FastAPI application factory and dependency wiring.
- Service configuration for SQLite and the location inputs required by the
  five clocks, once the configuration decision in ASB-000 is approved.
- The specified `controls`, `models`, and `aggregates` SQLite schema.
- Create-only control registration and implicit model registration.
- Canonical packed blob allocation, validation, encoding, indexing, mutation,
  decoding, and quarter merging.
- Strict ISO 8601 timestamp parsing with exactly millisecond precision and an
  explicit offset or `Z`.
- UTC quarter parsing, formatting, indexing, range filtering, and holding
  interval splitting.
- UTC, local, mean-solar, apparent-solar, and unequal-hours time-of-week
  bucketing and interval splitting.
- Holding and transition ingest through the specified main API.
- CSV generation through the specified export endpoint.
- Unit, storage, API, and end-to-end tests through the production application
  surface.
- Local architecture, operations, contract, and testing documentation.

### Out of scope

- Any change in the sibling `reporting-cli` repository.
- KDE, CTMC inference, preference estimation, plotting, tables, or reports.
- HTML, templates, dashboards, browser UI, htmx, or graphical control
  management.
- Snapshot creation, movement, monitoring, or snapshot-driven handoff.
- Dagster, sensors, scheduled reporting, Docker orchestration, or a second
  service process.
- A testing-only HTTP API, isolated test server, reset endpoint, or alternate
  data contract.
- Raw event persistence; the canonical database stores metadata and sufficient
  statistics only.
- Redesign of the packed blob or quarter-index model.
- Authentication, authorization, rate limiting, deployment infrastructure, and
  retention/rollover policy unless separately approved.

### Repository assumptions

- The repository is intentionally pre-bootstrap. At planning time it contains
  only `README.md`, `aggregation-service-spec.md`, and
  `shared-contract-spec.md`; all are untracked and the `main` branch has no
  commits.
- Those three local files plus `BOOTSTRAP_DECISIONS.md` are the
  repository-level source of truth. Parent planning documents add domain
  context but do not override the new-version specs and approved decisions.
- Implementation should use a conventional `src/` package layout and `tests/`
  hierarchy. Exact package/tool choices are settled in ASB-000/ASB-001.
- Tests may use temporary SQLite databases and FastAPI's in-process ASGI test
  client. They must exercise the same app, routes, storage, and ingest code used
  in production.
- The service must not mutate or depend directly on files in previous
  iteration repositories.

### Cross-repo assumptions

- `reporting-cli` is a separate, read-only client. It communicates only through
  the shared HTTP + CSV contract.
- The CLI never opens the aggregation SQLite database and does not consume
  packed blobs.
- Quarter filtering and merging happen in this service before CSV is returned.
- The CSV contract must remain consumable without sharing Python packages
  between the repositories.
- Any fixture or live contract check against `reporting-cli` is coordination
  only. It does not authorize implementation in that repository.

### Global definition of done

The task is done only when all ASB features are `completed`, every approval gate
is resolved, and:

- the four specified endpoints conform to the approved HTTP behavior;
- schema, blob encoding, quarter semantics, all-five-clock bucketing, holding
  milliseconds, and transition counts satisfy the canonical invariants;
- CSV output merges the selected quarters and matches the shared schema;
- invalid input, unknown resources, and duplicate controls produce the
  specified `400`/`404`/`409` classes;
- the full test, lint, format-check, and type-check suite passes;
- no critical or major review findings remain;
- documentation describes setup, configuration, control registration, API use,
  architecture, and verification commands;
- the working tree contains only intended files and is clean after the final
  commit;
- each feature has its own reviewed commit and ledger evidence; and
- no excluded legacy pattern has been introduced.

## 2. Repository and context findings

### Current repository and conventions

- This is the FastAPI aggregation-service half of the new split.
- The local repository has no Python package, dependency manifest, tests,
  database, CI, or commit history yet.
- The local README already establishes a deliberately narrow responsibility:
  deterministic ingest, aggregation, canonical storage, and CSV export.
- The approved local service spec defines exactly four public routes:
  - `POST /controls`
  - `POST /holding-intervals/{controlId}/{modelId}`
  - `POST /transitions/{controlId}/{modelId}`
  - `GET /data/{controlId}/{modelId}/data.csv`
- Request JSON must be strict and reject unknown fields.
- Malformed JSON and domain validation errors are `400`; unknown resources are
  `404`; duplicate control creation is `409`. FastAPI/Pydantic defaults
  therefore require deliberate exception mapping rather than accepting default
  `422` behavior.

### Parent planning findings

- The new split deliberately separates deterministic aggregation from
  interpretive reporting.
- The aggregation service is the sole database writer; the CLI is read-only.
- The cross-repo boundary is HTTP plus merged CSV, not snapshots or shared
  database access.
- All events are projected across exactly five clocks:
  `utc`, `local`, `mean_solar`, `apparent_solar`, `unequal_hours`.
- Buckets are five-minute, Monday-based time-of-week buckets, `0..2015`.
- Quarter windows are variable-length UTC calendar quarters.
- Holding values are real elapsed milliseconds split over every overlapped
  bucket. Transitions are counts placed in the containing bucket.
- Only human/user-initiated transitions are countable. The endpoint assumes
  callers send only countable transitions; the service does not infer
  attribution.
- Undefined clock mappings are skipped for that clock only; valid clocks still
  receive the event.
- Bad/integrity-failing data must not be added to aggregates.

### Preserved behavior from previous iterations

The following are reference invariants, not permission to copy old architecture:

- `B = 2016`, `C = 5`, `G = B × C = 10080`.
- Canonical clock indexes:
  `0=UTC`, `1=local`, `2=mean solar`, `3=apparent solar`,
  `4=unequal hours`.
- Controls have `2..10` states.
- A blob contains `N² × G` unsigned 64-bit values and therefore
  `N² × G × 8` bytes.
- Values are encoded as little-endian `u64`.
- Holdings occupy the first `N × G` values, grouped by state, clock, bucket.
- Non-self transitions occupy the remaining `N × (N−1) × G` values, grouped
  by source state and every destination except self.
- `hold_index(s,c,b) = s×G + c×B + b`.
- Transition destination offset is `to` when `to < from`, otherwise `to−1`.
- `trans_index = N×G + transition_group×G + c×B + b`.
- Self transitions have no storage slot.
- Blob length is validated whenever persisted bytes are read.
- Blob changes use an atomic SQLite read-modify-write transaction to avoid lost
  updates.
- Quarter index is
  `(UTC year − 1970) × 4 + (quarter number − 1)`.
- Holding intervals are half-open `[start, end)` and split first at UTC quarter
  boundaries, then at each clock's bucket boundaries.
- Previous working versions saturated `u64` counters instead of wrapping. This
  workflow preserves saturation unless ASB-000 explicitly chooses fail-fast
  overflow behavior.
- Structural control changes that alter `numStates` would invalidate blob shape;
  control updates are therefore out of scope for the create-only API.

### Important current and expected components

Current source-of-truth files:

- `README.md`
- `aggregation-service-spec.md`
- `shared-contract-spec.md`
- this workflow file

Expected implementation areas (exact names may be adjusted in ASB-001):

- `pyproject.toml`, lockfile, `.gitignore`, optional `Makefile`
- `src/aggregation_service/main.py` and application/config wiring
- `src/aggregation_service/api/` for request models, routes, and error mapping
- `src/aggregation_service/domain/` for blobs, quarters, timestamps, buckets,
  clocks, labels, and domain errors
- `src/aggregation_service/storage/` for schema and repositories
- `src/aggregation_service/services/` for holding, transition, and export
- `tests/unit/`, `tests/storage/`, `tests/api/`, `tests/integration/`
- local architecture/testing/operations documentation

### Existing tests, commands, and constraints

- There are no tests or project commands in this repo yet.
- Prior Python work demonstrates that this behavior is testable with standard
  library `sqlite3`, temporary databases, and precise blob assertions.
- The implementation workflow must establish one canonical command for each of:
  dependency sync, test, lint, format check, type check, and local server run.
- Tests must assert exact counters/bytes/CSV values, not merely response status
  or row counts.
- No test may require the reporting CLI, a browser, snapshots, or a secondary
  HTTP server.

### Risks and unknowns

1. The five clocks require an IANA time zone, latitude, and longitude, but the
   new control metadata intentionally contains only `controlId`, `numStates`,
   and optional `stateLabels`.
2. The exact astronomical library/algorithm and compatibility tolerance for
   solar clock calculations are not specified.
3. The schema gives `aggregates` a control foreign key but no composite model
   foreign key. Application checks are therefore required unless the approved
   schema is clarified.
4. FastAPI normally emits `422` for validation failures; the contract requires
   `400`.
5. Retention/quarter rollover remains intentionally TBD and must not be
    invented during bootstrap.

### Old patterns that must not be reintroduced

- SQLite snapshot export or snapshot handoff.
- Dagster, sensors, reporting services, or snapshot polling.
- A second/testing-only API, separate port, reset endpoint, or test-name
  database routing.
- Browser UI, dashboard, HTML pages, templates, htmx, JavaScript charts, or
  control forms.
- In-service KDE, CTMC, analytics JSON, plotting, or report generation.
- Direct reporting-CLI database access.
- Shared cross-repo runtime packages that bypass the HTTP + CSV contract.
- Epoch-millisecond request timestamps.
- UI-only metadata such as `control_type`.
- Sparse/map aggregate storage or per-clock/per-bucket database rows.
- Per-quarter CSV datasets when the endpoint promises one merged dataset.
- Automated transitions being counted as user transitions.
- Alternate clock sets, optional single-clock ingest, or changed clock order.

## 3. Approval gate and work breakdown

### ASB-000 — Resolve bootstrap contract decisions

This feature is an approval gate. No implementation feature becomes `ready`
until its applicable decisions are recorded.

Approved decisions:

1. **Metadata registration:** expose create-only `POST /controls`. Model IDs
   require no prior provisioning and are registered atomically by the first
   successful ingest for a known control. Failed ingest does not create a model.
2. **Location configuration:** require one service-level IANA time zone,
   latitude, and longitude from environment/settings. Do not add location fields
   to control metadata without a spec change.
3. **POST response:** return `204 No Content` after a synchronous committed
   ingest.
4. **Dense CSV:** for a known control/model, return all `5 × 2016 = 10080` rows,
   including zero rows, in canonical clock order and ascending bucket order.
   A valid range containing no aggregate rows therefore returns headers plus
   zero-valued dense rows.
5. **Overflow:** saturate persisted `u64` counters; merge/export using Python
   integers so cross-quarter sums never wrap.
6. **Atomicity:** make each HTTP ingest request atomic across every affected
   quarter. Use bounded retry only for SQLite busy/locked errors.
7. **Astronomy implementation:** preserve the latest Go iteration's documented
   formulas and behavior in Python, with golden tests around ordinary dates,
   DST, week wrap, and polar undefined cases.

Additional approved details are recorded in `BOOTSTRAP_DECISIONS.md`.

Future deviations requiring owner approval:

- Any additional metadata-management endpoint or change from create-only
  control registration and implicit model registration.
- Per-control rather than service-level location.
- Any deviation from the recommended POST status, dense CSV semantics, row
  order, overflow policy, or request atomicity.
- Any schema change from the local service spec.

### Feature dependency graph

| ID | Feature | Depends on | Safe parallel opportunity |
|---|---|---|---|
| ASB-000 | Contract decisions | none | none; approval gate |
| ASB-001 | Repository and app bootstrap | ASB-000 tool choices | none |
| ASB-002 | Metadata schema and SQLite transaction layer | ASB-001, ASB-000 | parallel with ASB-003/004 after shared skeleton |
| ASB-003 | Packed blob model | ASB-001 | parallel with ASB-002/004 |
| ASB-004 | Time, quarter, clock, and bucket primitives | ASB-001, ASB-000 | parallel with ASB-002/003 |
| ASB-005 | Holding ingest service | ASB-002, ASB-003, ASB-004 | none |
| ASB-006 | Transition ingest service | ASB-002, ASB-003, ASB-004 | parallel with ASB-005 if files are isolated |
| ASB-007 | FastAPI control/ingest routes and error contract | ASB-002, ASB-005, ASB-006 | none |
| ASB-008 | Quarter-filtered merged CSV export | ASB-002, ASB-003, ASB-004, ASB-000 | may begin after foundations; integrate after ASB-007 |
| ASB-009 | Contract/integration hardening and docs | ASB-007, ASB-008 | docs can start earlier; final checks cannot |
| ASB-010 | Final integration and release evidence | all | none |

Avoid concurrent ownership of `pyproject.toml`, app wiring, schema files, shared
errors, shared test fixtures, README, and the workflow ledger. The orchestrator
owns those integration hotspots.

## 4. Per-feature contracts

### ASB-000 — Contract decision record

- **Objective:** settle material gaps without expanding the architecture by
  accident.
- **Dependencies:** none.
- **Expected files/components:** this workflow ledger and, during execution, a
  short local decision record/spec clarification.
- **Acceptance criteria:** all seven decisions are accepted or replaced
  with explicit alternatives; effects on later acceptance criteria are
  recorded.
- **Implementation considerations:** new-version specs win over every older
  repository.
- **Targeted tests:** none.
- **Regression checks:** verify no approved decision introduces an excluded
  legacy pattern.
- **Documentation:** record decisions locally before implementation.
- **Suggested commit:** `docs: record aggregation bootstrap decisions`
- **Completion evidence:** owner approval reference, decision text, commit SHA.

### ASB-001 — Repository, tooling, configuration, and app skeleton

- **Objective:** create a reproducible Python project and minimal FastAPI app
  shape without implementing domain features.
- **Dependencies:** ASB-000 decisions affecting tooling/configuration.
- **Expected files/components:** project manifest/lockfile, `src/` package,
  settings object, application factory, lifespan/database initialization hook,
  test layout, lint/type/test configuration, `.gitignore`, command documentation.
- **Acceptance criteria:** clean dependency install; app imports and starts;
  settings validation rejects missing/invalid required values; no extra public
  business endpoints; test/lint/type commands run.
- **Implementation considerations:** keep framework code thin; avoid globals
  that make temporary DB testing difficult; pin supported Python version; use
  dependency injection for settings and connections.
- **Targeted tests:** app construction, settings validation, temporary database
  path, import smoke test.
- **Broader regression checks:** all repository commands execute from a clean
  checkout.
- **Documentation:** setup, run, configuration, and command quickstart.
- **Suggested commit:** `build: bootstrap FastAPI aggregation service`
- **Completion evidence:** command outputs, app import/start proof, file list,
  review resolution, commit SHA.

### ASB-002 — SQLite schema, metadata, and transactional storage

- **Objective:** implement the canonical schema and safe storage primitives.
- **Dependencies:** ASB-001 and approved registration/schema decisions.
- **Expected files/components:** schema initialization, connection factory,
  pragmas, control/model repositories, aggregate fetch/range query, atomic blob
  mutation helper, and create-control service.
- **Acceptance criteria:** exact three-table schema; foreign keys enabled;
  create-only control registration; model registration occurs atomically on
  first successful ingest; unknown pairs remain distinguishable;
  structural `numStates` changes are rejected after aggregates exist; aggregate
  writes are atomic and blob sizes are validated; no report-side writes.
- **Implementation considerations:** use parameterized SQL; encode
  `state_labels` as validated JSON; use `BEGIN IMMEDIATE` or an equivalent safe
  transaction; define connection lifetime for FastAPI; only retry
  busy/locked errors; avoid migrations copied from legacy schemas containing
  `control_type`.
- **Targeted tests:** schema idempotence, constraints/cascades, metadata
  round-trip, duplicate/unknown control, implicit model registration, malformed
  labels, blob size mismatch, transaction rollback, concurrent
  update/lost-update test.
- **Broader regression checks:** app startup against new and existing valid DB;
  foreign-key integrity check.
- **Documentation:** database ownership, schema, registration, backup caveat
  without adding snapshot workflow.
- **Suggested commit:** `feat: add canonical SQLite storage layer`
- **Completion evidence:** schema dump, focused test output, concurrency/rollback
  evidence, review resolution, commit SHA.

### ASB-003 — Canonical packed aggregate blob

- **Objective:** provide one authoritative implementation of blob shape,
  encoding, indexing, counter updates, and merge behavior.
- **Dependencies:** ASB-001.
- **Expected files/components:** constants, clock enum/order, blob class,
  index helpers, counter accessors, saturation helper, merge/decode iteration.
- **Acceptance criteria:** `2..10` states only; byte length
  `N²×10080×8`; little-endian `u64`; exact holding/transition index formulas;
  self transitions rejected; all valid cells uniquely cover their regions;
  merge is cell-wise and non-wrapping.
- **Implementation considerations:** do not use sparse structures as canonical
  storage; keep semantic accessors around flat bytes; fail on corrupted blob
  length; make CSV iteration deterministic.
- **Targeted tests:** formula goldens, first/last index, every transition group
  exactly once, all supported state counts, byte-order round-trip, invalid
  indexes, corrupt length, saturation at `2^64−1`, multi-blob merge.
- **Broader regression checks:** persisted bytes from ASB-002 round-trip through
  the blob abstraction.
- **Documentation:** local invariant/index-layout reference.
- **Suggested commit:** `feat: implement canonical packed aggregate blob`
- **Completion evidence:** exhaustive index test output, selected byte goldens,
  review resolution, commit SHA.

### ASB-004 — Timestamp, quarter, and five-clock bucketing primitives

- **Objective:** convert strict API timestamps into correct quarter and
  time-of-week projections for all clocks.
- **Dependencies:** ASB-001 and approved location/astronomy decisions.
- **Expected files/components:** strict timestamp parser, quarter value/parser,
  quarter index/range functions, bucket labels, clock mappers, interval
  splitters, undefined-clock error/result.
- **Acceptance criteria:** timestamps require exactly three fractional digits
  and explicit `Z`/offset; quarters accept only `YYYY-Q1..Q4`; filters are
  inclusive; Monday bucket zero and Sunday bucket 2015 are correct; interval
  slices conserve elapsed milliseconds for each defined clock; all five clocks
  use canonical indexes; undefined solar clocks are skipped only for themselves.
- **Implementation considerations:** operate on timezone-aware instants; use
  half-open intervals; handle DST skip/repeat by elapsed time, not naive wall
  subtraction; split at UTC quarter boundaries before clock buckets; document
  astronomy assumptions and tolerances.
- **Targeted tests:** timestamp format matrix; offset equivalence; quarter epoch,
  leap year, exact boundaries, cross-year ranges; bucket labels including
  `Sun 23:55-24:00`; DST spring/fall; week wrap; mean/apparent solar goldens;
  unequal-hour day/night and polar undefined cases; elapsed-time conservation.
- **Broader regression checks:** run ASB-003 tests and ensure every produced
  bucket is `0..2015`.
- **Documentation:** clock definitions, location settings, quarter format,
  timestamp grammar.
- **Suggested commit:** `feat: add quarter and five-clock time bucketing`
- **Completion evidence:** golden/conservation test output, documented library
  choice, review resolution, commit SHA.

### ASB-005 — Holding-interval ingest service

- **Objective:** atomically add one valid holding interval to every defined
  clock and affected UTC quarter.
- **Dependencies:** ASB-002, ASB-003, ASB-004.
- **Expected files/components:** holding command/service, domain validation,
  quarter fan-out, per-clock span application.
- **Acceptance criteria:** known control required; model is created atomically
  if absent; state in range;
  `start < end`; elapsed milliseconds are split exactly; cross-quarter events
  update the correct rows; all defined clocks update; undefined clocks alone
  are skipped; no counter cross-talk; a failure rolls back the whole request.
- **Implementation considerations:** perform API-independent service validation;
  saturate rather than wrap if approved; do not store raw events; do not count
  wall-clock duration across DST.
- **Targeted tests:** one bucket, multiple buckets, week wrap, quarter boundary,
  multiple quarters, offset timestamps, each clock, undefined unequal-hours,
  invalid interval/state/control, implicit model creation, corrupt blob, forced
  mid-request rollback, repeated/concurrent ingest.
- **Broader regression checks:** storage/blob/time suites.
- **Documentation:** holding semantics and half-open interval example.
- **Suggested commit:** `feat: implement holding interval aggregation`
- **Completion evidence:** exact SQLite/blob assertions, atomicity evidence,
  review resolution, commit SHA.

### ASB-006 — Transition ingest service

- **Objective:** atomically increment one directed user-transition counter for
  each defined clock.
- **Dependencies:** ASB-002, ASB-003, ASB-004.
- **Expected files/components:** transition command/service, validation,
  per-clock bucket application.
- **Acceptance criteria:** known control required; model is created atomically
  if absent; both states in range;
  self transition rejected; one quarter selected from event UTC instant; each
  defined clock increments exactly once; unrelated counters remain unchanged;
  undefined clocks do not block valid clocks.
- **Implementation considerations:** endpoint represents already-attributed
  user transitions; no automation/user classifier belongs here; saturate safely;
  keep holding and transition regions independent.
- **Targeted tests:** exact five-clock indexes, state-pair matrix, self/negative/
  out-of-range state, unknown control, implicit model creation, quarter boundary
  instant, DST, undefined unequal-hours, repeated/concurrent increments, corrupt
  blob rollback.
- **Broader regression checks:** storage/blob/time suites and holding
  no-cross-talk test.
- **Documentation:** explicitly state that callers must send only
  user-initiated transitions.
- **Suggested commit:** `feat: implement transition aggregation`
- **Completion evidence:** exact persisted counts, concurrency evidence, review
  resolution, commit SHA.

### ASB-007 — FastAPI control/ingest routes and error contract

- **Objective:** expose control creation, holding, and transition services
  through the exact shared HTTP routes and validation semantics.
- **Dependencies:** ASB-002, ASB-005, ASB-006.
- **Expected files/components:** strict Pydantic request models, routers,
  dependency wiring, exception handlers, OpenAPI-visible schemas.
- **Acceptance criteria:** exact paths and JSON field casing; create-only
  `POST /controls` returns `201`, rejects duplicates with `409`, and validates
  state labels; unknown fields, malformed JSON, timestamp errors, invalid
  states, and self transitions return `400`; unknown controls return `404`;
  ingest creates models implicitly and returns `204`; no epoch timestamps are
  accepted; no alternate ingest or testing routes.
- **Implementation considerations:** override FastAPI request-validation mapping
  carefully so path/query/domain errors retain intended status; do not expose
  stack details; synchronous response means data is committed before success.
- **Targeted tests:** valid request per endpoint; duplicate control; invalid
  state labels; malformed/truncated/non-object JSON; wrong content type if
  policy is set; missing/extra/wrong-type fields; timestamp matrix; unknown
  controls; implicit model persistence; failed-ingest model absence; app-level
  persistence assertion; route list assertion proving no legacy API.
- **Broader regression checks:** full service/unit suite.
- **Documentation:** curl examples and error table.
- **Suggested commit:** `feat: expose strict FastAPI ingest endpoints`
- **Completion evidence:** API test output, route inventory, sample responses,
  review resolution, commit SHA.

### ASB-008 — Merged quarter-filtered CSV export

- **Objective:** decode and sum selected aggregate rows and return the reporting
  CLI's canonical CSV.
- **Dependencies:** ASB-002, ASB-003, ASB-004, ASB-000; integrate with app after
  ASB-007.
- **Expected files/components:** export query/service, range parser, dense merge,
  bucket label formatter, CSV streaming/response route.
- **Acceptance criteria:** exact GET path and query names; no filters means all
  quarters; one-sided and two-sided inclusive ranges work; malformed or reversed
  ranges return `400`; unknown control/model returns `404`; selected quarters
  are merged before output; exact dynamic columns for `N` states and every
  directed non-self transition; exact clock slugs and `tow_bucket` format;
  approved deterministic row/empty-range behavior; CSV content type and
  disposition are sensible.
- **Implementation considerations:** query only selected blobs; validate every
  blob; use Python integers for merged totals; generate with `csv` utilities;
  avoid materializing unnecessary duplicate structures; never mutate storage;
  treat column order as contract.
- **Targeted tests:** header/order for 2, 3, 6, and 10 states; one/many quarter
  merge; inclusive endpoints; one-sided filters; no filters; empty valid range;
  bad formats/reversed range; unknown IDs; known model with no aggregates;
  corrupt blob; quoting/newlines; exact bucket labels and 10080-row coverage if
  dense behavior is approved.
- **Broader regression checks:** ingest through HTTP, export through HTTP, and
  verify exact resulting CSV cells.
- **Documentation:** CSV schema, ordering, quarter examples, zero-row policy.
- **Suggested commit:** `feat: export merged aggregate CSV data`
- **Completion evidence:** golden CSV fixtures/output, API tests, cross-repo
  fixture compatibility note, review resolution, commit SHA.
- **Reporting CLI coordination:** provide a stable CSV fixture or running-service
  sample for future CLI validation. Do not edit the CLI repo in this workflow.

### ASB-009 — Contract hardening, documentation, and operational clarity

- **Objective:** make the repository self-explanatory and prove the production
  API is sufficient for testing.
- **Dependencies:** ASB-007, ASB-008.
- **Expected files/components:** README refinement, architecture/invariants
  document, testing guide, configuration/registration guide, contract fixtures
  if useful, end-to-end tests.
- **Acceptance criteria:** a new agent can install, create a control, run,
  ingest, export, and test using only this repo; docs distinguish service and
  CLI responsibilities; no stale references to snapshots/UI/testing API; full
  route contract has end-to-end coverage.
- **Implementation considerations:** keep the local specs authoritative and
  update them only for approved clarifications; do not duplicate large amounts
  of parent documentation.
- **Targeted tests:** end-to-end scenario from API control creation through
  holding/transition ingest to merged CSV; documentation commands smoke-tested.
- **Broader regression checks:** full test/lint/type/format suite.
- **Documentation:** this feature owns all final local docs.
- **Suggested commit:** `docs: complete aggregation service operating guide`
- **Completion evidence:** tested command transcript, doc link check, review
  resolution, commit SHA.

### ASB-010 — Final integration and completion report

- **Objective:** verify the repository as one coherent deliverable.
- **Dependencies:** ASB-000 through ASB-009.
- **Expected files/components:** no new production feature by default; final
  fixes, ledger completion, and report.
- **Acceptance criteria:** all global done conditions and final integration
  checks pass; no unresolved critical/major issues; minor issues fixed or
  justified; clean tree; coherent commit history.
- **Implementation considerations:** fixes belong in focused commits if they
  materially cross feature boundaries; do not squash away ledger traceability
  unless the owner requests it.
- **Targeted tests:** full suite plus clean-environment bootstrap.
- **Broader regression checks:** every documented verification command.
- **Documentation:** final status and any approved remaining limitations.
- **Suggested commit:** `test: verify aggregation service integration`
- **Completion evidence:** full command outputs, history/tree checks,
  cross-boundary verification, final report, commit SHA.

## 5. Mandatory execution loop

Every feature follows:

`inspect → implement → test → CodeRabbit review → fix issues → retest and re-review → commit → record completion`

Detailed rules:

1. **Inspect:** re-read this feature contract, current specs, dependency commits,
   owned files, and current tree status. Mark the ledger `in_progress`.
2. **Implement:** change only the feature's owned scope. Record any discovered
   contract conflict immediately.
3. **Test:** run targeted tests first, then the listed broader checks.
4. **CodeRabbit review:** inspect the diff and run the
   `coderabbit:code-review` skill against the feature changes. Parse and
   classify CodeRabbit issues as critical, major, or minor. A supplementary
   orchestrator or sub-agent review may cover domain-specific invariants, but
   does not replace the required CodeRabbit review.
5. **Fix issues:** resolve every critical/major issue. Fix minor issues or enter
   a concrete justification in the ledger.
6. **Retest and re-review:** rerun every test affected by fixes and all required
   feature checks. If review-driven fixes changed code, rerun the
   `coderabbit:code-review` skill and resolve its new review before committing.
7. **Commit:** verify only intended changes are present, then create the
   suggested focused commit (wording may be adjusted).
8. **Record completion:** store commit SHA, commands/results, review resolutions,
   files changed, and next action in the ledger.

A feature cannot be `completed` until:

- every acceptance criterion is satisfied;
- required targeted and regression checks pass;
- the required CodeRabbit review completed successfully;
- no unresolved critical or major finding remains;
- minor findings are fixed or explicitly justified;
- the working tree contains only intended changes at commit time;
- the feature commit exists; and
- the ledger contains the SHA and verification evidence.

If a feature cannot meet these rules, set it to `blocked`, record the exact
blocker and safe state, and do not mark dependent work `ready`.

## 6. Orchestration model

### Main orchestrator responsibilities

- Own this workflow, dependency state, approval gates, and durable ledger.
- Re-inspect the current tree before each feature and protect unrelated user
  changes.
- Define file ownership before delegation and prevent overlapping edits.
- Keep local specs and approved decisions authoritative.
- Review every delegated diff and verify claims with local commands.
- Run the `coderabbit:code-review` skill for every implemented feature and
  record its issues and resolutions in the durable ledger.
- Resolve cross-feature interfaces and shared-file changes.
- Run integration tests, contract checks, history checks, and final reporting.
- Create commits only after review/retest criteria are satisfied.

### Sub-agent use

The orchestrator may create short-lived sub-agents for bounded, non-overlapping
work such as:

- ASB-003 blob implementation/tests;
- ASB-004 time/quarter investigation or golden-test research;
- independent review of a completed feature diff;
- documentation review against the specs.

Delegation is limited to one child layer. Children may not spawn children
without explicit owner approval. The assignment must state objective,
dependencies, files owned, forbidden files, tests, and required handoff
evidence.

### Persistent child thread/worktree

Use a persistent child thread/worktree only when a feature is large,
multi-session, and owns a stable non-overlapping file set—for example ASB-004
clock primitives. Do not use one for a small edit, a shared integration file,
or work requiring frequent changes to app wiring/schema/README. Creating such a
thread is an execution action and happens only after the workflow is approved.

### Review and integration of child results

The child returns its diff/commit, tests, decisions, and known limitations. The
orchestrator then:

1. reads the actual diff;
2. checks it against new-version specs and this feature contract;
3. runs targeted tests independently;
4. runs the required `coderabbit:code-review` skill against the integrated
   feature changes;
5. resolves findings with the child or locally;
6. reruns CodeRabbit after review-driven code changes;
7. integrates without silently overwriting concurrent work; and
8. runs all affected regression checks.

Child success is not feature completion. The orchestrator remains responsible
for app coherence, database correctness, API/CSV compatibility, integration
tests, commits, and ledger state.

## 7. Durable progress ledger

Allowed statuses:

- `pending`: dependencies or approval not yet satisfied.
- `ready`: dependencies complete and files available.
- `in_progress`: implementation currently active.
- `review`: implementation/tests complete; findings under review.
- `blocked`: cannot safely proceed; blocker and owner are recorded.
- `completed`: all completion rules, commit, and evidence recorded.

Ledger table:

| Feature | Status | Dependencies | Worker/thread | Files owned | Test results | Review findings/resolutions | Commit SHA | Blockers | Next action |
|---|---|---|---|---|---|---|---|---|---|
| ASB-000 | completed | — | main orchestrator | workflow/decision docs | documentation checks passed | owner decisions approved; CodeRabbit could not diff the repository root commit because it has no parent | `a04ca66` | — | complete |
| ASB-001 | completed | ASB-000 | main orchestrator | project/app skeleton | 9 tests; Ruff lint/format; strict mypy passed | CodeRabbit found one major transaction issue; fixed with commit/rollback tests; rerun raised 0 issues | `590de48` | — | complete |
| ASB-002 | completed | ASB-001 | main orchestrator | storage/schema | 15 focused tests; 58 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues | `999e735` | — | complete |
| ASB-003 | completed | ASB-001 | main orchestrator | domain/blob | 34 focused tests; 43 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues | `7fc898e` | — | complete |
| ASB-004 | completed | ASB-001 | main orchestrator | domain/time/clocks | 34 focused tests; 92 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues after one rate-limit cooldown | `580917b` | — | complete |
| ASB-005 | completed | ASB-002/003/004 | main orchestrator | holding service/tests | 4 focused tests; 96 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues after origin was connected | `df341b1` | — | complete |
| ASB-006 | completed | ASB-002/003/004 | main orchestrator | transition service/tests | 5 focused tests; 101 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues | `fb4abde` | — | complete |
| ASB-007 | completed | ASB-002/005/006 | main orchestrator | control/ingest API/tests | 12 focused tests; 113 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues | `e0f2b9d` | — | complete |
| ASB-008 | completed | ASB-002/003/004/000 | main orchestrator | export service/API/tests | 7 focused tests; 120 full tests; Ruff and mypy passed | CodeRabbit raised 0 issues | `d7f63fe` | — | complete |
| ASB-009 | completed | ASB-007/008 | main orchestrator | docs/e2e tests | 1 focused e2e test; 121 full tests; Ruff and mypy passed | CodeRabbit found one minor missing status assertion; fixed; rerun raised 0 issues | `f5cf618` | — | complete |
| ASB-010 | completed | all | main orchestrator | integration/ledger | frozen sync; 121 tests; Ruff; mypy; schema/route/blob checks passed | full-branch CodeRabbit review raised 0 issues | `d766e24` | — | complete |

For an active feature, append a dated evidence block below the table:

```text
Feature:
Started:
Worker/thread:
Base commit:
Files owned:
Inspection notes:
Commands and results:
Review findings:
Resolutions:
Commit SHA:
Blockers:
Next action:
```

Update the ledger after every state transition and immediately after a commit.
It is the restart point after interruption.

Feature: ASB-000
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: unborn `main`
Files owned: workflow and local decision/specification documents
Inspection notes: owner approved the seven bootstrap decisions with a
create-only `POST /controls` endpoint and implicit model registration.
Commands and results: `git diff --check` passed after removing trailing
whitespace. CodeRabbit CLI 0.4.5 was installed and authenticated, but its
uncommitted mode cannot inspect an unborn branch and its committed mode cannot
derive a diff for a root commit with no parent.
Review findings: no CodeRabbit issues were produced because the CLI rejected
the root-commit review context before analysis.
Resolutions: recorded the CodeRabbit root-commit limitation; CodeRabbit remains
mandatory for every implementation feature now that the repository has a
valid `HEAD`.
Commit SHA: `a04ca66`
Blockers: none
Next action: begin ASB-001.

Feature: ASB-001
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `8e3f185`
Files owned: project manifest/lockfile, app/config/database skeleton, bootstrap
tests, Makefile, README bootstrap instructions, and workflow ledger state
Inspection notes: Python 3.12.7 and uv 0.8.0 were available. The app factory
accepts injected settings and exposes no business routes.
Commands and results: `uv sync --all-groups` succeeded; 9 pytest tests passed;
Ruff lint and format checks passed; strict mypy passed.
Review findings: CodeRabbit raised one major issue: successful writes in the
SQLite connection context manager were not committed.
Resolutions: added explicit commit/rollback behavior and persistence/rollback
regression tests. CodeRabbit rerun raised 0 issues.
Commit SHA: `590de48`
Blockers: none
Next action: implement ASB-002, ASB-003, and ASB-004 foundations.

Feature: ASB-003
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `c94a468`
Files owned: `src/aggregation_service/domain/blob.py`,
`src/aggregation_service/domain/__init__.py`, blob unit tests, and ledger state
Inspection notes: preserved the canonical 2016-bucket, five-clock,
little-endian `u64` layout and transition destination compaction.
Commands and results: 34 focused blob tests and 43 full tests passed; Ruff lint
and format checks passed; strict mypy passed.
Review findings: CodeRabbit raised 0 issues.
Resolutions: none required.
Commit SHA: `7fc898e`
Blockers: none
Next action: implement ASB-002 storage.

Feature: ASB-002
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `7fc898e`
Files owned: storage package, application schema initialization, storage tests,
and ledger state
Inspection notes: implemented the exact three-table schema, create-only control
registration, implicit model registration inside the aggregate transaction,
inclusive aggregate range reads, and bounded locked/busy retry.
Commands and results: 15 focused storage tests and 58 full tests passed; Ruff
lint and format checks passed; strict mypy passed. Eight concurrent writers
produced the exact expected counter with no lost updates.
Review findings: CodeRabbit raised 0 issues.
Resolutions: none required.
Commit SHA: `999e735`
Blockers: none
Next action: implement ASB-004 time and clock primitives.

Feature: ASB-004
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `999e735`
Files owned: strict timestamp, quarter, bucket, local/solar clock primitives,
their unit tests, and ledger state
Inspection notes: ported the latest Go formulas and earliest-instant bucket
boundary searches, including DST fold reversal and polar undefined behavior.
Commands and results: 34 focused time/clock tests and 92 full tests passed;
Ruff lint and format checks passed; strict mypy passed.
Review findings: the first CodeRabbit attempt was rate-limited because the new
repository has no remote; after the prescribed cooldown, CodeRabbit raised 0
issues.
Resolutions: waited for the free CLI limit to reset and completed the mandatory
review without bypassing it.
Commit SHA: `580917b`
Blockers: none
Next action: implement ASB-005 holding ingest.

Feature: ASB-005
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `580917b`
Files owned: holding service, holding service tests, and ledger state
Inspection notes: validates strict timestamps and state range before mutation,
splits by UTC quarter, projects each quarter slice across every defined clock,
and relies on one storage transaction for request atomicity.
Commands and results: 4 focused holding tests and 96 full tests passed; Ruff
lint and format checks passed; strict mypy passed.
Review findings: the first CodeRabbit attempt was rate-limited because the
repository had no remote. After the owner connected `origin`, CodeRabbit raised
0 issues.
Resolutions: reran the mandatory review successfully after remote setup.
Commit SHA: `df341b1`
Blockers: none.
Next action: commit ASB-005 and begin ASB-006.

Feature: ASB-006
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `df341b1`
Files owned: transition service, transition service tests, and ledger state
Inspection notes: validates directed state pairs, projects one event instant
onto every defined clock, selects the UTC quarter, and uses implicit model
registration inside one atomic aggregate mutation.
Commands and results: 5 focused transition tests and 101 full tests passed;
Ruff lint and format checks passed; strict mypy passed.
Review findings: CodeRabbit raised 0 issues.
Resolutions: none required.
Commit SHA: `fb4abde`
Blockers: none.
Next action: implement ASB-007 strict control and ingest routes.

Feature: ASB-007
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `fb4abde`
Files owned: API models/routes/error mapping, app router wiring, API tests, and
ledger state
Inspection notes: exposed create-only controls plus holding and transition
routes with exact JSON aliases, strict extra-field rejection, and deliberate
FastAPI validation remapping from 422 to 400.
Commands and results: 12 focused API tests and 113 full tests passed; Ruff lint
and format checks passed; strict mypy passed.
Review findings: CodeRabbit raised 0 issues.
Resolutions: none required.
Commit SHA: `e0f2b9d`
Blockers: none.
Next action: implement ASB-008 merged dense CSV export.

Feature: ASB-008
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `e0f2b9d`
Files owned: CSV export service and route, export API tests, route inventory
update, and ledger state
Inspection notes: export validates inclusive quarter ranges, queries only
selected blobs, emits dynamic state/transition columns, and writes all 10080
rows in canonical order even for empty selected data.
Commands and results: 7 focused export tests and 120 full tests passed; Ruff
lint and format checks passed; strict mypy passed.
Review findings: CodeRabbit raised 0 issues.
Resolutions: none required.
Commit SHA: `d7f63fe`
Blockers: none.
Next action: complete ASB-009 documentation and end-to-end hardening.

Feature: ASB-009
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `d7f63fe`
Files owned: README refinement, architecture/operations/testing guides,
production-surface end-to-end test, and ledger state
Inspection notes: documented installation, required location configuration,
control registration, ingest, dense CSV export, database ownership, test
commands, and responsibility boundaries without reintroducing legacy patterns.
Commands and results: focused end-to-end test and 121 full tests passed; Ruff
lint and format checks passed; strict mypy passed; Makefile command expansion
matched the documented commands.
Review findings: CodeRabbit raised one minor issue: bounded CSV responses were
parsed before their status codes were asserted.
Resolutions: added explicit Q1 and Q2 status assertions; CodeRabbit rerun raised
0 issues.
Commit SHA: `f5cf618`
Blockers: none.
Next action: execute ASB-010 final integration.

Feature: ASB-010
Started: 2026-06-19
Worker/thread: main orchestrator
Base commit: `f5cf618`
Files owned: final integration verification and workflow ledger
Inspection notes: verified the complete branch against the approved local
specifications and confirmed no snapshot, testing-only API, UI, analytics, or
epoch-millisecond request behavior was introduced.
Commands and results: `uv sync --frozen --all-groups`, `make test` (121
passing), `make lint`, `make format-check`, and `make typecheck` passed. A
separate production-surface script verified all four OpenAPI routes, the exact
three-table schema, SQLite integrity/foreign keys, canonical blob lengths, and
10080-row CSV export. Git history and ignored artifact checks passed.
Review findings: final CodeRabbit review against `main` raised 0 issues.
Resolutions: none required. The sole remaining test output is a third-party
Starlette TestClient deprecation warning; all behavior passes and no service
contract is affected.
Commit SHA: `d766e24`
Blockers: none.
Next action: workflow complete.

## 8. Failure and escalation rules

### Decisions requiring owner approval

- Every ASB-000 decision or a later material change to it.
- Public API additions/removals, route/schema/status changes, or CSV contract
  changes.
- Database schema or packed blob/quarter representation changes.
- A new cross-repo dependency or any edit to `reporting-cli`.
- A retained raw-event table, authentication/deployment expansion, retention
  policy, or other scope growth.
- Replacing an existing approved astronomical behavior after fixtures exist.

### Credentials, permissions, and external actions

- Missing package/network access, filesystem permission, or tool credentials
  are recorded as blockers after safe local alternatives are exhausted.
- Package installation requiring network permission must request it explicitly.
- Pushes, pull requests, releases, deployments, database replacement, and edits
  outside this repo require separate authorization.
- Never delete or overwrite an existing canonical database without explicit
  approval and a verified backup plan.

### Conditions that block execution

- An unresolved ASB-000 decision needed by the current feature.
- Conflict between new local specs that materially changes behavior.
- Corrupt existing aggregate blobs encountered in a real database.
- Test failures indicating elapsed-time loss, wrong quarter ownership, wrong
  clock/index mapping, lost updates, or CSV contract drift.
- Unrelated user edits overlap files required by the feature.
- Any critical/major review issue that remains unresolved.
- CodeRabbit is unavailable, unauthenticated, fails, or times out after the
  review skill's prescribed wait window.
- A proposed implementation requires a forbidden legacy pattern.

### Safe retry limits

- Retry deterministic test/tool commands once after correcting an identified
  local cause; repeated unexplained failure becomes a blocker.
- SQLite busy/locked operations may use a documented bounded retry/backoff
  policy (recommended maximum three retries) and must never retry validation,
  integrity, or corrupt-blob failures.
- Network/dependency operations may be retried once for a transient failure,
  then require escalation.
- Never loop indefinitely or hide flaky tests with repeated retries.

### Resume after interruption

1. Read this workflow and the latest ledger evidence.
2. Inspect `git status`, current branch, recent commits, and active worktrees/
   threads.
3. Verify the recorded feature SHA and rerun its last required command if state
   is uncertain.
4. Reconcile uncommitted files against recorded ownership; do not discard them.
5. Move the feature to the truthful status and continue from the first
   incomplete execution-loop step.
6. Do not restart completed work unless verification proves its evidence stale.

## 9. Final integration stage

ASB-010 performs, in order:

1. Fresh dependency sync/install from the committed manifest and lockfile.
2. Format check, lint, and static type check.
3. Full unit, storage, API, integration, and concurrency test suite.
4. Cross-feature scenario:
   - initialize a temporary canonical database;
   - create a multi-state control through `POST /controls`;
   - implicitly register a model through the first successful ingest;
   - ingest holding intervals spanning buckets and a UTC quarter boundary;
   - ingest a directed user transition;
   - export all quarters and bounded ranges;
   - assert exact CSV cells for all five clocks and absence of cross-talk.
5. Validation/error matrix confirming required `400`, `404`, and `409`
   behavior.
6. Route inventory confirming only the approved API surface (plus framework
   documentation routes if intentionally retained).
7. CSV boundary verification against `reporting-cli` assumptions:
   exact URL/query names, dynamic columns, clock slugs, bucket labels, merged
   range semantics, and a consumable fixture. This is read-only coordination;
   do not implement in the CLI repo.
8. SQLite checks: schema, foreign keys, integrity check, blob lengths, and
   aggregate key/quarter correctness.
9. Documentation command verification from a clean environment.
10. Git checks: intended commits in dependency order, no accidental generated
    databases/caches/secrets, and clean working tree.
11. Final `coderabbit:code-review` skill pass across the integrated changes,
    plus orchestrator review of cross-feature invariants, with resolution of
    every critical/major issue and a CodeRabbit rerun after resulting code
    fixes.
12. Final completion report listing features/SHAs, verification commands,
    contract decisions, remaining justified minor issues, and explicit
    confirmation that excluded patterns were not added.

## Workflow summary

This workflow builds the service from foundations outward: first settle the few
material contract gaps, then establish the Python app, implement three parallel
domain/storage foundations, add holding and transition ingestion, expose the
strict FastAPI contract, add merged CSV export, and finish with documentation
and end-to-end verification. It preserves the settled dense blob and UTC
quarter model while deliberately excluding snapshots, UI, analytics, and
testing-only APIs.

## Dependency-ordered execution sequence

1. ASB-000 contract decisions
2. ASB-001 repository/app bootstrap
3. ASB-002, ASB-003, ASB-004 foundations
4. ASB-005 and ASB-006 ingest services
5. ASB-007 control/ingest HTTP routes
6. ASB-008 merged CSV export
7. ASB-009 docs and contract hardening
8. ASB-010 final integration

## Parallelization recommendations

- After ASB-001, ASB-002 storage, ASB-003 blobs, and ASB-004 time/clocks may run
  in parallel with exclusive file ownership.
- After those converge, ASB-005 holding and ASB-006 transition may run in
  parallel if they do not both edit shared storage, errors, or fixtures.
- ASB-008 export service work may begin alongside ASB-007 route work, but the
  orchestrator should own final router/app integration.
- Documentation can evolve throughout, but ASB-009 owns final reconciliation.
- Keep shared configuration, app factory, schema, README, and ledger under the
  main orchestrator to reduce merge risk.

## Key risks and resolved decisions

- ASB-000 decisions are approved and recorded in `BOOTSTRAP_DECISIONS.md`.
- Controls are created through a create-only public endpoint; models are
  registered implicitly by successful ingest.
- Clock location uses required service-level settings.
- Ingest success uses `204 No Content`; control creation uses `201 Created`.
- CSV export is dense with 10080 canonical rows.
- Astronomy preserves the latest Go iteration's documented behavior in Python.
- Ingest is atomic across affected quarters, locked/busy retries are bounded,
  persisted counters saturate, and export merges use Python integers.

## Exact orchestrator launch prompt

```text
Execute the approved workflow in:
/Users/christopheranderberg/projects/home-automation-analytics/home-automation-schedule-analytics-fastapi-typer/aggregation-service/.codex/workflows/aggregation-service-bootstrap.md

Work only in the aggregation-service repository unless I explicitly authorize
otherwise. Treat README.md, aggregation-service-spec.md,
shared-contract-spec.md, and the approved ASB-000 decisions as authoritative.
Use previous repositories only as reference for the preserved domain/storage
invariants identified by the workflow.

Act as the main orchestrator. Maintain the durable ledger in the workflow file,
enforce feature dependencies and exclusive file ownership, and use at most one
child-agent layer. Follow the mandatory loop for every feature:
inspect → implement → test → CodeRabbit review → fix issues → retest and
CodeRabbit re-review when code changed → commit → record completion.

Do not begin implementation until ASB-000 decisions are approved and recorded.
Then execute features in dependency order, using the documented safe
parallelization only where file ownership does not overlap. Use the
`coderabbit:code-review` skill for every implemented feature and for final
integration, rerunning it after review-driven code changes. Review and verify
all delegated work yourself. Create one focused commit per completed feature,
record its SHA and test/review evidence, and keep the working tree limited to
intended changes.

Do not add snapshots, a testing-only API, UI/HTML work, analytics/KDE/CTMC,
epoch-millisecond API timestamps, direct reporting-CLI database access, or any
other excluded legacy pattern. Do not edit the reporting-cli repository; use it
only for read-only boundary verification.

Finish with ASB-010 full integration, contract verification, git/documentation
checks, and a concise completion report. Stop and ask for approval whenever the
workflow's escalation rules require it.
```

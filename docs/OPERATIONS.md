# Operating Guide

## Configuration

The service requires:

- `HAA_TIMEZONE`: IANA time zone for local clock projection.
- `HAA_LATITUDE`: latitude in `[-90, 90]`.
- `HAA_LONGITUDE`: longitude in `[-180, 180]`.

`HAA_DB_PATH` defaults to `data/data.sqlite`.

## Start locally

```bash
make sync

HAA_TIMEZONE=America/Los_Angeles \
HAA_LATITUDE=37.7749 \
HAA_LONGITUDE=-122.4194 \
HAA_DB_PATH=data/data.sqlite \
make run
```

The service creates the database parent directory and initializes the canonical
schema on startup.

## Register a control

```bash
curl -i -X POST http://127.0.0.1:8000/controls \
  -H 'Content-Type: application/json' \
  -d '{"controlId":"light","numStates":3,"stateLabels":["off","dim","bright"]}'
```

Control creation is create-only. Model IDs are registered implicitly by the
first successful ingest.

## Ingest events

```bash
curl -i -X POST http://127.0.0.1:8000/holding-intervals/light/weekday \
  -H 'Content-Type: application/json' \
  -d '{"state":1,"startTime":"2025-01-06T00:00:00.000Z","endTime":"2025-01-06T00:05:00.000Z"}'

curl -i -X POST http://127.0.0.1:8000/transitions/light/weekday \
  -H 'Content-Type: application/json' \
  -d '{"fromState":0,"toState":1,"timestamp":"2025-01-06T00:02:00.000Z"}'
```

Only already-attributed user transitions belong on the transition endpoint.

## Export data

```bash
curl -o data.csv \
  'http://127.0.0.1:8000/data/light/weekday/data.csv?start-quarter=2025-Q1&end-quarter=2025-Q4'
```

The response contains one header plus 10080 dense rows. A valid range with no
stored aggregates still returns zero-valued rows.

## Database ownership

Do not allow reporting tools to open or mutate the live SQLite database.
Ordinary filesystem-level backup procedures should stop writes or otherwise
provide SQLite-consistent copying. This project intentionally does not provide
a snapshot workflow.

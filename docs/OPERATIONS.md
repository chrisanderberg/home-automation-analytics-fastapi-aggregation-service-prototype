# Operating Guide

## Docker Compose

Create local settings and choose a non-placeholder password:

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose logs -f api
```

Compose runs three roles:

- `db`: PostgreSQL with data in the named `postgres_data` volume.
- `migrate`: a one-shot `alembic upgrade head` using the API image.
- `api`: FastAPI/Uvicorn on `http://127.0.0.1:8000`.

Inside Compose the database hostname is `db`, not `localhost`. PostgreSQL is
not published to the host in the normal stack.

Stop containers without deleting data:

```bash
docker compose down
```

`docker compose down --volumes` permanently deletes the local PostgreSQL
volume. Use it only when an intentional clean reset is wanted.

## Configuration

The API requires:

- `HAA_DATABASE_URL`: PostgreSQL connection URL.
- `HAA_TIMEZONE`: IANA time zone.
- `HAA_LATITUDE`: latitude in `[-90, 90]`.
- `HAA_LONGITUDE`: longitude in `[-180, 180]`.

The committed `.env.example` contains development placeholders only. Keep the
real `.env` ignored and use platform-managed secrets outside local development.

## Migrations

Apply migrations explicitly before a locally run API:

```bash
HAA_DATABASE_URL=postgresql://aggregation:aggregation@127.0.0.1:54329/aggregation_test \
uv run alembic upgrade head
```

Compose performs this step through its one-shot `migrate` service. The API does
not create or alter tables during startup.

## Local tests

```bash
make test-db
make test
make lint
make format-check
make typecheck
```

The test database is published only on loopback port `54329` and is named
`aggregation_test`.

## Backup and restore

Back up with PostgreSQL-native tools against the database service:

```bash
docker compose exec -T db pg_dump -U aggregation -d aggregation -Fc > aggregation.dump
```

Restore into an intentionally prepared empty database:

```bash
docker compose exec -T db pg_restore -U aggregation -d aggregation --clean --if-exists < aggregation.dump
```

Test restores before relying on them. Do not let reporting tools connect to or
mutate the canonical database; the supported downstream boundary remains HTTP
plus merged CSV.

## Existing SQLite data

This migration does not automatically move, overwrite, or delete SQLite files.
A production cutover requires a separate validation-first transfer procedure
and an explicit backup/approval step.

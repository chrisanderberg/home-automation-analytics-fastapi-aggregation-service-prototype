.PHONY: sync test test-db test-db-stop migrate lint format format-check typecheck run compose-up compose-down

sync:
	uv sync --all-groups

test:
	docker compose --profile test up -d --wait test-db
	uv run pytest

test-db:
	docker compose --profile test up -d --wait test-db

test-db-stop:
	docker compose --profile test stop test-db

migrate:
	uv run alembic upgrade head

lint:
	uv run ruff check .

format:
	uv run ruff format .

format-check:
	uv run ruff format --check .

typecheck:
	uv run mypy src tests

run:
	uv run uvicorn aggregation_service.main:create_app --factory --reload

compose-up:
	docker compose up --build -d --wait

compose-down:
	docker compose down

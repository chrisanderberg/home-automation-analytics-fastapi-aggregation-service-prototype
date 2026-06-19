.PHONY: sync test lint format format-check typecheck run

sync:
	uv sync --all-groups

test:
	uv run pytest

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

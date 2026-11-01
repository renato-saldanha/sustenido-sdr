.PHONY: install check test format

install:
	uv sync

check:
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest

test:
	uv run pytest

format:
	uv run ruff check --fix .
	uv run ruff format .

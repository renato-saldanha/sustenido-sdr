.PHONY: install check test format

install:
	uv sync

check:
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest -m "not live and not timing"
	uv run pytest -m "timing and not live" -n 0

test:
	uv run pytest

format:
	uv run ruff check --fix .
	uv run ruff format .

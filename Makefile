.PHONY: setup run test lint docker

# Install dependencies and import stations (offline, a few seconds).
setup:
	uv sync
	uv run python manage.py migrate
	uv run python manage.py load_cities
	uv run python manage.py load_fuel_stations

run:
	uv run python manage.py runserver

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

docker:
	docker compose up --build

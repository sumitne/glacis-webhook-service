.PHONY: up down build migrate seed test logs

up:
	docker compose up --build -d

down:
	docker compose down

build:
	docker compose build

migrate:
	docker compose run --rm migrate

seed:
	python scripts/seed_demo.py

test:
	pytest tests/ -v

logs:
	docker compose logs -f api worker

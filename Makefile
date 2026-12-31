PYTHON ?= ./venv/bin/python

.PHONY: api worker beat frontend mcp migrate test test-frontend typecheck lint-frontend build docs-dev docs-build docker-up docker-full docker-down

api:
	$(PYTHON) -m uvicorn app.main:app --reload

worker:
	$(PYTHON) -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

beat:
	$(PYTHON) -m celery -A app.tasks.celery_app beat -l info

frontend:
	cd frontend && pnpm dev

mcp:
	$(PYTHON) -m app.mcp_server

migrate:
	$(PYTHON) -m alembic upgrade head

test:
	$(PYTHON) -m unittest discover -s tests -t .

test-frontend:
	cd frontend && pnpm run test

typecheck:
	cd frontend && pnpm exec vue-tsc --noEmit

lint-frontend:
	cd frontend && pnpm run lint:code

build:
	cd frontend && pnpm run build

docs-dev:
	cd site && pnpm run dev

docs-build:
	cd site && pnpm run build

docker-up:
	docker compose up -d

docker-full:
	docker compose --profile full up -d --build

docker-down:
	docker compose --profile full down

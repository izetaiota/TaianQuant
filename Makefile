PYTHON ?= ./venv/bin/python

.PHONY: api worker beat frontend migrate test test-frontend typecheck build

api:
	$(PYTHON) -m uvicorn app.main:app --reload

worker:
	$(PYTHON) -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

beat:
	$(PYTHON) -m celery -A app.tasks.celery_app beat -l info

frontend:
	cd frontend && pnpm dev

migrate:
	$(PYTHON) -m alembic upgrade head

test:
	$(PYTHON) -m unittest discover -s tests -t .

test-frontend:
	cd frontend && ./node_modules/.bin/tsx --test src/views/quant/ai-chat/utils/markdown.test.ts

typecheck:
	cd frontend && ./node_modules/.bin/vue-tsc --noEmit

build:
	cd frontend && ./node_modules/.bin/vue-tsc --noEmit && ./node_modules/.bin/vite build

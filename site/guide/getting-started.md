# Quick Start

## Architecture Overview

| Layer | Stack |
|---|---|
| **Frontend** | Vue 3, Vite, Element Plus, TailwindCSS, KLineCharts v10, ECharts 6 |
| **Backend** | Python 3.11+, FastAPI, Async SQLAlchemy 2 |
| **Database** | PostgreSQL 16 + TimescaleDB |
| **Task Queue** | Celery + RabbitMQ (broker) + Redis (result backend) |
| **Market Data** | Tushare Pro API, AkShare, public quote feeds |

## 1. Start Services (Docker Compose)

Start infrastructure only for local development, or use the `full` profile to build and run the entire backend, Celery workers, and Nginx frontend container:

```sh
# Infrastructure only (TimescaleDB + Redis + RabbitMQ)
docker compose up -d

# Or full-stack containerized deployment (Web UI on http://localhost:8080)
docker compose --profile full up -d --build
```

| Service | Default Port | Default Credentials / DB |
|---|---|---|
| PostgreSQL + TimescaleDB | `5432` | `taianquant` / `taianquant123` / DB `taianquant` |
| Redis | `6379` | DB `0` |
| RabbitMQ | `5672` (UI: `15672`) | `taianquant` / `taianquant123` / vhost `taianquant` |

If connecting to an existing PostgreSQL instance manually, enable TimescaleDB first:

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;
```

> [!IMPORTANT]
> Before deploying on a public server, update `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `DB_PASSWORD`, `RABBITMQ_PASSWORD`, and `INIT_ADMIN_PASSWORD` in `.env`.

## 2. Backend Environment & Migrations

```sh
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` to set `TUSHARE_TOKEN`, then run Alembic migrations:

```sh
./venv/bin/python -m alembic upgrade head
```

## 3. Start API, Worker, and Beat

Open three terminals from the repository root:

```sh
# Terminal 1: FastAPI
./venv/bin/python -m uvicorn app.main:app --reload

# Terminal 2: Celery Worker (include all 4 queues)
./venv/bin/python -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# Terminal 3: Celery Beat (single instance only)
./venv/bin/python -m celery -A app.tasks.celery_app beat -l info
```

Swagger API documentation is served at `http://localhost:8000/docs`.

## 4. Start Frontend & Initial Login

```sh
cd frontend
pnpm install
pnpm dev
```

Open `http://localhost:5173` (or `http://localhost:8080` when using `docker compose --profile full up -d --build`).

On first boot (when no superuser exists), the backend creates bootstrap superuser `INIT_ADMIN_USERNAME` (defaults to `admin`):
- Uses `INIT_ADMIN_PASSWORD` from `.env` if set;
- Otherwise generates a random temporary password and logs it to the terminal on startup.

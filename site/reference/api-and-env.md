# API & Environment Variables

## Key API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/market/screener` | Paginated multi-factor stock screener |
| `GET` | `/api/v1/market/stock-detail/{ts_code}` | Stock profile & latest quote |
| `GET` | `/api/v1/market/daily/{ts_code}` | Paginated daily OHLCV bars |
| `GET` | `/api/v1/market/indicators/{ts_code}` | Technical indicator history |
| `POST` | `/api/v1/data/trigger/{task_key}` | Trigger Celery data sync job |
| `GET` | `/api/v1/data/task-summary` | Latest sync run summary |
| `GET` | `/api/v1/short-term/emotion/latest` | Latest market emotion snapshot |
| `GET` | `/api/v1/monitor-engine/scan` | Evaluate watchlist & holding rules |
| `GET` | `/api/user/list`, `/api/role/list` | RBAC user & role management |

Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

## Environment Variables (`.env`)

| Variable | Description | Default |
|---|---|---|
| `TUSHARE_TOKEN` | Tushare Pro API Token (required for sync) | — |
| `DB_HOST` / `DB_PORT` | PostgreSQL + TimescaleDB host & port | `localhost` / `5432` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | Database credentials & database name | `taianquant` / `taianquant123` / `taianquant` |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` | Redis connection settings | `localhost` / `6379` / `0` |
| `RABBITMQ_HOST` / `RABBITMQ_PORT` / `RABBITMQ_VHOST` | RabbitMQ host, port & vhost | `localhost` / `5672` / `taianquant` |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | RabbitMQ credentials | `taianquant` / `taianquant123` |
| `JWT_SECRET_KEY` | JWT signing key (must override in production) | Placeholder default |
| `FIELD_ENCRYPTION_KEY` | Fernet key for DB-stored secrets (LLM keys, webhooks) | Falls back to `JWT_SECRET_KEY` if empty |
| `INIT_ADMIN_USERNAME` | Initial superuser username on empty DB | `admin` |
| `INIT_ADMIN_PASSWORD` | Bootstrap password for initial superuser | Random password logged at startup |
| `API_PORT` / `WEB_PORT` | Host ports for full-stack Docker Compose (`--profile full`) | `8000` / `8080` |
| `CORS_ORIGINS` | Allowed frontend origins (comma-separated) | `http://localhost:5173,...,http://localhost:3006,...` |

## Testing Offline

```sh
# Backend Python unit tests (353 tests, no external DB required)
./venv/bin/python -m unittest discover -s tests -t .

# Frontend TypeScript & unit tests
cd frontend
pnpm exec vue-tsc --noEmit
pnpm run test
```

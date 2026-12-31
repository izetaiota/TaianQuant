**English** | [简体中文](README.zh-CN.md)

# TaianQuant

> Mindset first, technique second · A local-first A-share (SSE / SZSE / BSE) quantitative research, backtesting, and post-market review platform.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![Docs](https://img.shields.io/badge/Docs-VitePress-646cff.svg)](https://izetaiota.github.io/TaianQuant/)

> Documentation site source lives in [`site/`](site/) (auto-deployed via GitHub Pages once the repository is public; run locally with `cd site && pnpm install && pnpm dev`).

> [!WARNING]
> **Investment Risk & Compliance Disclaimer**
> 1. **Not Financial Advice**: This project is strictly for quantitative engineering research, strategy backtesting, and personal post-market journaling. It **does not constitute investment advice, return guarantees, or wealth-management services**. Historical backtests, rule-based scores, and AI-generated research notes carry sample bias and model hallucination risks.
> 2. **No Automated Live Trading**: Built-in Paper / Shadow trading is strictly isolated inside your local database and never connects to any live brokerage execution gateway.
> 3. **Third-Party Data Compliance**: Market quotes, fundamentals, and news modules rely on Tushare Pro, AkShare, and public market/financial feeds. Users must obtain their own credentials and strictly comply with each provider's rate limits and Terms of Service.

A local-first China A-share quantitative research platform built with **Tushare Pro + TimescaleDB + Vue 3**, covering a real-time market cockpit, multi-factor stock screening, forward-adjusted (QFQ) backtesting, 104+ open-source quantitative factors, evidence-anchored multi-agent AI analysis, and a full **Pre-Market 7-Factor Plan / Intraday T+1 / Post-Market 3-Ledger & 4+4 Review** workflow.

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | Vue 3 + Vite + Element Plus + TailwindCSS (based on [Art Design Pro](https://github.com/Daymychen/art-design-pro)) |
| **Backend** | Python 3.11+ + FastAPI + SQLAlchemy 2 (Async) |
| **Database** | PostgreSQL 16 + TimescaleDB (hypertables) |
| **Task Queue** | Celery + RabbitMQ (broker) + Redis (result backend) |
| **Data Sources** | Tushare Pro API / AkShare / Public Market Data Feeds |
| **Charting** | KLineCharts v10 (Candlesticks + MA / MACD / RSI / KDJ / BOLL / Causal Structure Overlays) + ECharts 6 |

---

## Core Modules

- **Market Cockpit** — Core China A-share indices and intraday curves, industry/concept sector rotation and constituents, institutional net money flow, 30 thematic sub-sector chains, and 24/7 market flashes.
- **Data Center** — Manual and scheduled sync for stock basics, daily & minute bars, adjustment factors (`adj_factor`), daily valuation metrics, technical indicators, financial statements, and ETF share flows.
- **Screener & Stock Detail** — Multi-criteria & preset filtering (market cap, PE/PB, turnover, trend/volume setups); KLineCharts QFQ daily chart, indicator sub-panes, and causal price-structure levels.
- **Strategy Studio & Backtesting** — Built-in strategies plus 104+ local open-source factors, full-market QFQ single-stock/portfolio backtesting, ADV capacity deferral, SHA-256 frozen replay, `1M/3M/6M` lookahead-free thesis review, and Paper/Shadow (`5m`/`1D`) tracking.
- **AI Stock Analysis & Assistant Workspace** — Parallel multi-analyst research reports anchored and verified against local structured data (exportable to standalone HTML); AI Chat with `@stock` context injection, `/` slash prompts, and custom OpenAI-compatible model routing.
- **Emotion & Monitoring** — Market emotion scoring & consecutive limit-up ladders, post-close rule evaluation (encrypted Feishu / DingTalk webhooks), 4-dimension portfolio inspection, and **Pre-Market 7-Factor Plans + 4+4 Post-Market 3-Ledger Reviews** (see [below](#emotion--monitoring)).
- **Config Center & RBAC Admin** — Encrypted database storage for LLM API keys / webhook secrets, RBAC users/roles/menus, audit logs, and service monitoring.

---

## Quick Start

### 1. Start Infrastructure Services

Launch PostgreSQL 16 + TimescaleDB, Redis, and RabbitMQ in one command using the included Docker Compose file (ports match `.env.example`):

```sh
# Option A: Infrastructure only (run FastAPI/Celery/Vite locally for dev)
docker compose up -d

# Option B: Full-stack containers (DB + Redis + RabbitMQ + API + Worker + Beat + Nginx Web UI on :8080)
docker compose --profile full up -d --build
```

If using existing local instances instead, ensure the following default ports and configurations match `.env.example`:

| Service | Default Address | Required Setup |
|---------|-----------------|----------------|
| PostgreSQL 16 + TimescaleDB | `localhost:5432` | Enable TimescaleDB extension; create user & DB (`taianquant` by default) |
| RabbitMQ | `localhost:5672` | Create user & vhost (`taianquant` by default) with configure/write/read permissions |
| Redis | `localhost:6379` | Running instance, default DB `0` |

For manual PostgreSQL instances, enable TimescaleDB as a database superuser before initializing tables:

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;
```

> **Security Notice**: Before exposing the app on a public network or multi-user server, replace the default `JWT_SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `DB_PASSWORD`, `RABBITMQ_PASSWORD`, and `INIT_ADMIN_PASSWORD` in `.env`.

### 2. Backend Setup

Run from the repository root (create the virtual environment once):

**Windows (PowerShell)**

```powershell
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

**macOS / Linux (zsh / bash)**

```zsh
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

Edit `.env` to provide your `TUSHARE_TOKEN` and adjust `DB_*`, `RABBITMQ_*`, and `REDIS_*` if needed.

### 3. Database Migration

In development, FastAPI auto-creates missing tables on startup when `AUTO_INIT_DB=true`. To apply versioned Alembic migrations explicitly:

**Windows (PowerShell)**

```powershell
.\venv\Scripts\python.exe -m alembic upgrade head
```

**macOS / Linux (zsh / bash)**

```zsh
./venv/bin/python -m alembic upgrade head
```

### 4. Start Backend Services

Open three terminals at the repository root. Ensure the Worker `-Q` flag covers all four queues, and run only one Celery Beat instance:

**Windows (PowerShell)**

```powershell
# Terminal 1: FastAPI
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload

# Terminal 2: Celery Worker
.\venv\Scripts\python.exe -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# Terminal 3: Celery Beat
.\venv\Scripts\python.exe -m celery -A app.tasks.celery_app beat -l info
```

**macOS / Linux (zsh / bash)**

```zsh
# Terminal 1: FastAPI
./venv/bin/python -m uvicorn app.main:app --reload

# Terminal 2: Celery Worker
./venv/bin/python -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# Terminal 3: Celery Beat
./venv/bin/python -m celery -A app.tasks.celery_app beat -l info
```

> You can check queue consumers and upstream freshness under **Data Center → Data Sources**.
> If multiple sources appear stale, confirm the Celery Worker is running with all queues enabled.

Swagger UI: `http://localhost:8000/docs`

If port `8000` is already occupied, inspect the listening process:

**Windows (PowerShell)**

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress, LocalPort, OwningProcess
```

**macOS / Linux**

```zsh
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

To use another backend port, pass `--port 8001` to Uvicorn and update `VITE_API_PROXY_URL` in `frontend/.env.development` to `http://127.0.0.1:8001`.

### 5. Start Frontend

In a new terminal at the repository root:

```sh
cd frontend
pnpm install
pnpm dev
```

Default frontend URL: `http://localhost:5173` (customizable via `VITE_PORT` in `frontend/.env.development`; default `CORS_ORIGINS` allows both `5173` and `3006`).
On first startup (when no superuser exists), the backend initializes superuser `INIT_ADMIN_USERNAME` (default `admin`):
- If `INIT_ADMIN_PASSWORD` is set in `.env`, that password is used.
- Otherwise, a random temporary password is generated and printed in the startup logs—log in and change it immediately.

### 6. Optional Integrations (MCP Server & Chrome Extension)

- **Read-only MCP Server (`app/mcp_server.py`)**: Exposes 14 read-only JSON-RPC 2.0 tools over stdio (`search_stocks`, `get_stock_daily`, `get_market_emotion_latest`, `get_backtest_result`, `get_latest_stock_analysis`, `get_stock_evidence_pack`, `get_paper_account_shadow`, etc.) for external AI clients (Claude Desktop / Cursor / Antigravity):
  ```sh
  ./venv/bin/python -m app.mcp_server
  ```
- **Chrome Douyin Collector (`extension/`)**: Load `extension/` as an unpacked extension in Chrome (`chrome://extensions`), sign in via the popup with your TaianQuant account, and submit Douyin URLs directly to `/api/v1/news/submit`.

---

## Initial Data Sync Order

Run the initial sync in sequence so dependent queries and indicators have baseline data:

### Option A: Web UI (Recommended)

1. Navigate to **Quant Trading → Stock Detail**
2. Click **Initialize Stock List** next to the search box (syncs `stock_basic`, ~30–60s)
3. Open **Data Center** and trigger in order: Daily Bars → Daily Basic Metrics → Technical Indicators

### Option B: curl Commands

**Windows (PowerShell)**

```powershell
# 1. Stock list (stock_basic)
curl.exe -X POST http://localhost:8000/api/v1/market/sync-stock-list

# 2. Daily bars (stock_daily)
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/daily

# 3. Daily valuation metrics (PE / PB / turnover / market cap)
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/daily_basic

# 4. Technical indicators (MA / MACD / RSI / KDJ / BOLL)
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/indicators

# 5. Financial statements (optional)
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/financial
```

Check task summary:

```powershell
curl.exe http://localhost:8000/api/v1/data/task-summary
```

**macOS / Linux (zsh / bash)**

```zsh
# 1. Stock list (stock_basic)
curl -X POST http://localhost:8000/api/v1/market/sync-stock-list

# 2. Daily bars (stock_daily)
curl -X POST http://localhost:8000/api/v1/data/trigger/daily

# 3. Daily valuation metrics (PE / PB / turnover / market cap)
curl -X POST http://localhost:8000/api/v1/data/trigger/daily_basic

# 4. Technical indicators (MA / MACD / RSI / KDJ / BOLL)
curl -X POST http://localhost:8000/api/v1/data/trigger/indicators

# 5. Financial statements (optional)
curl -X POST http://localhost:8000/api/v1/data/trigger/financial
```

Check task summary:

```zsh
curl http://localhost:8000/api/v1/data/task-summary
```

### Data Required for Emotion & Monitoring

Trigger these syncs in **Data Center**:

| Task Key | Content | Purpose |
|----------|---------|---------|
| `trade_calendar` | Trading calendar | Open market checks and latest closed trading day resolution |
| `limit_up` | Limit-up/down pools & Kaipanla rankings | Emotion scoring, consecutive board ladders, limit signals |
| `top_list` | Dragon-Tiger List | Emotion structure factor and institutional/seat signals |
| `theme` | Thematic boards | Theme momentum and short-term/thematic portfolio tags |
| `traders` | Notable trader directory (monthly, optional) | Maps Dragon-Tiger seats to known trading desks |
| `daily`, `daily_basic` | Daily OHLCV & valuation metrics | Money-making effect factor, rules, and portfolio inspection |

---

## Emotion & Monitoring

Accessible under **Emotion & Monitoring** in the sidebar. All calculations are deterministic from local database tables and do not place orders.

### Three Core Views

| View | Function | Methodology |
|------|----------|-------------|
| **Market Emotion** | Daily emotion score (0–100), market cycle phase, factor breakdown, consecutive limit-up ladder, themes, briefs, and viewpoint verification | 35% Heat + 40% Profit Effect + 25% Structure with limit-down penalties; scored against rolling 250 trading days. Phases: Freezing / Recovery / Warming / Climax / Pullback / Ebb |
| **Monitor Engine** | Watchlist & holding rule evaluation after market close (Opportunity / Risk / Watch / None), event logs, and local historical signal hit rates | 20 rule signals + 9 threshold conditions; signals lacking local 250-day directional support are listed without weight |
| **Portfolio Inspection** | 4-dimension scoring for holdings with recorded shares & cost basis, plus 7-factor plan & 4+4 review drawer access | 45% Position Health + 25% Resilience + 20% Diversification + 10% Style Fit across Aggressive / Balanced / Conservative presets |

### Scheduled Celery Beat Jobs

| Time (Trading Days, CST) | Job | Target Table |
|--------------------------|-----|--------------|
| 07:30 (Mondays) | Sync trading calendar | `trade_calendar` |
| 18:20 | Sync limit-up/down pools & Kaipanla boards | `stock_limit_pool`, `stock_kpl_limit` |
| 18:35 / 18:50 | Sync Dragon-Tiger List & themes | `stock_top_list`, `theme_kpl` |
| 19:10 | Compute market emotion snapshot | `market_emotion_snapshot` |
| 19:30 | Post-close rule scan & notifications | `monitor_event`, `notify_log` |
| 19:45 | Portfolio inspection | `inspection_snapshot` |
| 08:40 / 20:00 | Pre-market / post-market consensus | `viewpoint_consensus` |
| 20:20 | Next-day consensus verification | `viewpoint_check` |
| 08:45 / 20:30 | Push morning / evening briefs | `notify_log` |

Restart Celery Worker and Beat after adding or modifying scheduled tasks.

### Notifications

Configure Feishu or DingTalk custom webhook URLs and signing secrets under **Monitor Engine → Notification Settings**, then verify delivery with **Send Test Message**. Secrets are encrypted in PostgreSQL and never returned in API responses.

### Unit Tests

```sh
./venv/bin/python -m unittest discover -s tests -t .
```

All Python unit tests run offline without external database or network dependencies.

---

## Key API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/api/v1/market/screener` | Multi-factor paginated stock screener |
| `GET`  | `/api/v1/market/industry-list` | Industry list |
| `GET`  | `/api/v1/market/stock-detail/{ts_code}` | Stock profile + latest quote |
| `GET`  | `/api/v1/market/stock-search?q=keyword` | Prefix / fuzzy stock search |
| `POST` | `/api/v1/market/sync-stock-list` | Sync full `stock_basic` list |
| `POST` | `/api/v1/market/sync-stock/{ts_code}` | Sync single stock profile & daily bars |
| `GET`  | `/api/v1/market/daily/{ts_code}` | Paginated daily OHLCV bars |
| `GET`  | `/api/v1/market/indicators/{ts_code}` | Query technical indicators |
| `POST` | `/api/v1/market/compute-indicators/{ts_code}` | Compute indicators for a single stock |
| `POST` | `/api/v1/data/trigger/{task_key}` | Trigger batch sync task |
| `GET`  | `/api/v1/data/task-status/{task_id}` | Query Celery task status |
| `GET`  | `/api/v1/data/sync-logs` | Paginated sync logs |
| `GET`  | `/api/v1/data/task-summary` | Latest summary per sync task |
| `GET`  | `/api/v1/monitor/*` | System service health status |
| `GET`  | `/api/v1/short-term/emotion/latest` | Latest emotion snapshot (plus `emotion`, `ladder`, `themes`, `consensus`, `brief`) |
| `GET`  | `/api/v1/monitor-engine/scan` | Evaluate watchlist & holdings (plus rule CRUD, `reliability`, `events`, `notify/*`, `inspection/*`) |
| `GET`  | `/api/user/list` | RBAC user management |
| `GET`  | `/api/role/list` | RBAC role management |

---

## Project Structure

```
TaianQuant/
├── app/
│   ├── main.py                  # FastAPI entry point & middleware
│   ├── core/
│   │   ├── config.py            # Settings loaded from .env (pydantic-settings)
│   │   ├── database.py          # Async SQLAlchemy engine & session
│   │   └── response.py          # Unified ok() response helper
│   ├── models/
│   │   ├── market.py            # Market, stock, financial, indicator, user & role models
│   │   ├── short_term.py        # Limit-up pools, Dragon-Tiger list, themes, emotion snapshots
│   │   ├── event.py             # Reports, money flow, shareholding changes, unlocks, forecasts
│   │   ├── viewpoint.py         # Consensus & next-day checks
│   │   └── monitor.py           # Watchlist, rules, events, notification logs, inspections
│   ├── routers/                 # FastAPI route modules (auth, market, backtest, analysis, cockpit, etc.)
│   ├── services/                # Core engines (Tushare, AI stock analysis, backtest, structure, emotion, paper trading)
│   └── tasks/                   # Celery Beat & async task definitions
├── tests/                       # Unit & integration tests
├── frontend/                    # Vue 3 frontend (Art Design Pro)
│   ├── src/
│   │   ├── api/                 # Axios API clients
│   │   ├── views/               # quant, cockpit, data, monitor, config, system views
│   │   └── router/              # Dynamic & static routes
│   ├── .env.development         # Dev proxy config (proxies /api to localhost:8000)
│   └── vite.config.ts
├── alembic/                     # Database migrations
├── extension/                   # Chrome MV3 extension (Douyin URL submission)
├── Dockerfile                   # Backend API & Celery image (Python 3.11 + TA-Lib)
├── docker-compose.yml           # Local infra & full-stack compose (--profile full)
├── LICENSE                      # MIT License
├── requirements.txt
└── .env.example                 # Environment variable template
```

---

## Environment Variables (`.env`)

See [.env.example](.env.example) for the full template:

| Variable | Description | Default |
|----------|-------------|---------|
| `TUSHARE_TOKEN` | Tushare Pro API Token (required for full market sync) | — |
| `DB_HOST` / `DB_PORT` | PostgreSQL + TimescaleDB host & port | `localhost` / `5432` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | Database credentials & name | `taianquant` / `taianquant123` / `taianquant` |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` | Redis connection settings | `localhost` / `6379` / `0` |
| `RABBITMQ_HOST` / `RABBITMQ_PORT` / `RABBITMQ_VHOST` | RabbitMQ host, port & vhost | `localhost` / `5672` / `taianquant` |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | RabbitMQ credentials | `taianquant` / `taianquant123` |
| `JWT_SECRET_KEY` | JWT signing secret (must change in production) | Placeholder default |
| `FIELD_ENCRYPTION_KEY` | Fernet key for encrypted DB secrets (must change in production) | Falls back to `JWT_SECRET_KEY` if empty |
| `INIT_ADMIN_USERNAME` | Initial superuser username created on empty DB | `admin` |
| `INIT_ADMIN_PASSWORD` | Initial password for bootstrap superuser | Random password logged at startup if empty |
| `API_PORT` / `WEB_PORT` | Host ports for full-stack Docker Compose (`--profile full`) | `8000` / `8080` |
| `CORS_ORIGINS` | Allowed frontend origins (comma-separated) | `http://localhost:5173,...,http://localhost:3006,...` |

---

## License & Acknowledgements

- Licensed under the [MIT License](LICENSE).
- Frontend built upon [Art Design Pro](https://github.com/Daymychen/art-design-pro), with charting powered by [KLineCharts](https://klinecharts.com/) and [Apache ECharts](https://echarts.apache.org/).
- Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines and pre-commit checks.

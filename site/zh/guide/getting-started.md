# 快速开始

## 技术栈概览

| 层级 | 技术选型 |
|---|---|
| **前端** | Vue 3、Vite、Element Plus、TailwindCSS、KLineCharts v10、ECharts 6 |
| **后端** | Python 3.11+、FastAPI、SQLAlchemy 2（异步） |
| **数据库** | PostgreSQL 16 + TimescaleDB |
| **任务队列** | Celery + RabbitMQ（broker）+ Redis（result backend） |
| **数据源** | Tushare Pro API、AkShare、公开行情接口 |

## 1. 启动基础服务或全栈容器（Docker Compose）

使用仓库根目录自带编排一键启动底层中间件，或加上 `--profile full` 一键构建并拉起前后端与 Celery 全栈服务：

```sh
# 仅启动 TimescaleDB + Redis + RabbitMQ（适合本地联调）
docker compose up -d

# 或全栈容器化一键部署（前端默认访问 http://localhost:8080）
docker compose --profile full up -d --build
```

| 服务 | 默认端口 | 默认账号 / 数据库 |
|---|---|---|
| PostgreSQL + TimescaleDB | `5432` | `taianquant` / `taianquant123` / 库名 `taianquant` |
| Redis | `6379` | 库 `0` |
| RabbitMQ | `5672`（管理台 `15672`） | `taianquant` / `taianquant123` / vhost `taianquant` |

若接入既有 PostgreSQL 实例，请先以管理员身份启用扩展：

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;
```

> [!IMPORTANT]
> 公网或多人服务器部署前，请务必替换 `.env` 中的 `JWT_SECRET_KEY`、`FIELD_ENCRYPTION_KEY`、`DB_PASSWORD`、`RABBITMQ_PASSWORD` 与 `INIT_ADMIN_PASSWORD`。

## 2. 后端环境与数据库迁移

```sh
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

在 `.env` 填入有效的 `TUSHARE_TOKEN`，随后执行 Alembic 迁移：

```sh
./venv/bin/python -m alembic upgrade head
```

## 3. 启动 API、Worker 与 Beat

打开三个终端窗口，分别在仓库根目录启动对应进程（Worker 的 `-Q` 需覆盖全部 4 个队列，Beat 只启单实例）：

```sh
# 终端 1：FastAPI
./venv/bin/python -m uvicorn app.main:app --reload

# 终端 2：Celery Worker
./venv/bin/python -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# 终端 3：Celery Beat
./venv/bin/python -m celery -A app.tasks.celery_app beat -l info
```

Swagger 接口文档地址：`http://localhost:8000/docs`。

## 4. 启动前端与首次登录

```sh
cd frontend
pnpm install
pnpm dev
```

浏览器访问 `http://localhost:5173`（若使用 `docker compose --profile full up -d --build` 全栈启动，则访问 `http://localhost:8080`）。

系统首次启动（库中尚无超级管理员时）会自动初始化超级管理员 `INIT_ADMIN_USERNAME`（默认为 `admin`）：
- 若 `.env` 中已设置 `INIT_ADMIN_PASSWORD`，则使用该密码；
- 若留空，后端将随机生成临时密码并输出在启动日志中，请登录后及时修改。

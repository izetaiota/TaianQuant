# API 路由与环境变量

## 核心接口概览

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/v1/market/screener` | 多维度分页选股器 |
| `GET` | `/api/v1/market/stock-detail/{ts_code}` | 个股资料与最新行情 |
| `GET` | `/api/v1/market/daily/{ts_code}` | 个股日线分页查询 |
| `GET` | `/api/v1/market/indicators/{ts_code}` | 技术指标查询 |
| `POST` | `/api/v1/data/trigger/{task_key}` | 手动触发数据同步任务 |
| `GET` | `/api/v1/data/task-summary` | 各同步任务最近执行摘要 |
| `GET` | `/api/v1/short-term/emotion/latest` | 最新市场情绪快照 |
| `GET` | `/api/v1/monitor-engine/scan` | 扫描评估监控池标的 |
| `GET` | `/api/user/list`、`/api/role/list` | RBAC 用户与角色管理 |

完整交互式文档可在后端启动后访问 `http://localhost:8000/docs`。

## 环境变量说明（`.env`）

| 变量 | 说明 | 默认值 |
|---|---|---|
| `TUSHARE_TOKEN` | Tushare Pro Token（同步全市场数据必填） | — |
| `DB_HOST` / `DB_PORT` | PostgreSQL + TimescaleDB 主机与端口 | `localhost` / `5432` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | 数据库账号、密码与库名 | `taianquant` / `taianquant123` / `taianquant` |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` | Redis 地址与库号 | `localhost` / `6379` / `0` |
| `RABBITMQ_HOST` / `RABBITMQ_PORT` / `RABBITMQ_VHOST` | RabbitMQ 地址与虚拟主机 | `localhost` / `5672` / `taianquant` |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | RabbitMQ 账号与密码 | `taianquant` / `taianquant123` |
| `JWT_SECRET_KEY` | JWT 签名密钥（公网部署必改） | 占位默认值 |
| `FIELD_ENCRYPTION_KEY` | 配置中心敏感字段 Fernet 加密密钥（公网部署必改） | 留空降级使用 `JWT_SECRET_KEY` |
| `INIT_ADMIN_USERNAME` | 空库首次初始化的超级管理员用户名 | `admin` |
| `INIT_ADMIN_PASSWORD` | 首次启动自动创建超级管理员的初始密码 | 留空随机生成并输出到日志 |
| `API_PORT` / `WEB_PORT` | 全栈 Docker Compose（`--profile full`）宿主机映射端口 | `8000` / `8080` |
| `CORS_ORIGINS` | 允许跨域访问的前端 Origin（逗号分隔） | `http://localhost:5173,...,http://localhost:3006,...` |

## 离线测试命令

```sh
# 后端单元测试（353 项测试，无需外连数据库）
./venv/bin/python -m unittest discover -s tests -t .

# 前端类型检查与单元测试
cd frontend
pnpm exec vue-tsc --noEmit
pnpm run test
```

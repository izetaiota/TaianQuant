[English](README.md) | **简体中文**

# TaianQuant · 泰安量化

> 心态第一，技术第二 · 聚焦沪深北 A 股的研究、回测与盘后复盘平台

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![Docs](https://img.shields.io/badge/Docs-VitePress-646cff.svg)](https://izetaiota.github.io/TaianQuant/zh/)

> 项目在线文档源码位于 [`site/`](site/)（仓库公开后可通过 GitHub Pages 自动发布；本地预览：`cd site && pnpm install && pnpm dev`）。

> [!WARNING]
> **投资风险与合规免责声明**
> 1. **非投资建议**：本项目仅用于量化工程研究、策略回测与个人复盘留痕，**不构成任何投资建议、收益承诺或实盘代客理财工具**；任何历史回测、指标打分、AI 研报均存在样本偏差与模型幻觉风险，请独立审慎决策。
> 2. **无自动实盘下单**：内置模拟盘（Paper / Shadow）严格隔离于本地数据库，不连接任何券商实盘交易柜台。
> 3. **第三方数据源合规**：行情、基本面与资讯模块分别依赖 Tushare Pro、AkShare 及公开行情/财经接口，使用者需自行申请个人凭证并严格遵守各平台频率限制与使用条款。

基于 **Tushare Pro + TimescaleDB + Vue 3** 的 A 股纯本地量化投研平台，涵盖行情驾驶舱、多维度筛选、前复权回测、104+ 本地开源因子工坊、多智能体 AI 投研与「盘前 7 要素 / 盘中 T+1 / 盘后三本账 & 4+4 复盘」闭环。

---

## 技术栈

| 层级 | 技术 |
|------|------|
| **前端** | Vue 3 + Vite + Element Plus + TailwindCSS（基于 [Art Design Pro](https://github.com/Daymychen/art-design-pro)） |
| **后端** | Python 3.11+ + FastAPI + SQLAlchemy 2（异步） |
| **数据库** | PostgreSQL 16 + TimescaleDB（时序超表） |
| **任务队列** | Celery + RabbitMQ（broker）+ Redis（backend） |
| **数据源** | Tushare Pro API / AkShare / 公开财经行情代理 |
| **图表** | KLineCharts v10（K 线 + MA / MACD / RSI / KDJ / BOLL / 因果结构叠加） + ECharts 6 |

---

## 功能模块

- **市场驾驶舱** — 沪深北 A 股核心指数与分时、行业/概念板块热点与成分股、主力资金净流、30 细分产业观察链与 7×24 财经快讯
- **数据管理** — 一键/定时同步：股票基础信息、日线/分钟线行情、历史复权因子、每日指标、技术指标、财务报表与 ETF 份额
- **股票筛选器与详情** — 多维度条件/预设筛选（市值、PE/PB、换手率、趋势/量价条件）；KLineCharts 日线前复权 K 线、多指标附图与因果结构位标注
- **策略工坊与量化回测** — 内置多套策略与 104+ 本地开源量化因子，支持全市场前复权单股/组合回测、ADV 容量延后、SHA-256 冻结重放、`1M/3M/6M` 无后见复核与 Paper/Shadow（5m/1D）模拟盘对照
- **AI 股票分析与助手工作台** — 多角色协同生成受本地结构化证据锚定校验的研报（可导出独立 HTML）；AI 助手支持 `@个股` 上下文注入、`/` 快捷指令与自定义 OpenAI 兼容模型路由
- **情绪与监控** — 市场情绪打分与连板梯队、盘后规则监控（支持飞书/钉钉加密通知）、持仓四维巡检及 **盘前 7 要素 + 4+4 复盘三本账**，详见[下文](#情绪与监控)
- **配置中心与系统管理** — 数据库加密存储 LLM API Key / 通知密钥、RBAC 用户/角色/菜单权限、操作日志与运行监控

---

## 快速启动

### 1. 准备基础服务

推荐使用仓库自带的 Docker Compose 一键启动基础服务，或使用 `full` Profile 一键拉起全套前后端容器（端口与 `.env.example` 对齐）：

```sh
# 方式 A：仅启动数据库与消息队列中间件（本地开发 FastAPI / Celery / Vite）
docker compose up -d

# 方式 B：全栈容器化一键启动（含 API + Worker + Beat + Nginx 前端，默认访问 :8080）
docker compose --profile full up -d --build
```

如需手动安装或复用已有实例，下表是 `.env.example` 使用的默认本地端口：

| 服务 | 默认地址 | 所需配置 |
|------|----------|----------|
| PostgreSQL 16 + TimescaleDB | `localhost:5432` | 安装 TimescaleDB 扩展，创建账号和数据库（模板均为 `taianquant`） |
| RabbitMQ | `localhost:5672` | 创建账号和虚拟主机（模板均为 `taianquant`），授予读写配置权限 |
| Redis | `localhost:6379` | 启动服务，默认使用库 `0` |

首次使用手动 PostgreSQL 实例时，以管理员身份连接数据库并执行：

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;
```

> **安全提醒**：公网或多人环境部署前，请务必修改 `.env` 中的 `JWT_SECRET_KEY`、`FIELD_ENCRYPTION_KEY`、`DB_PASSWORD`、`RABBITMQ_PASSWORD` 与 `INIT_ADMIN_PASSWORD`。

### 2. 后端环境

在项目根目录执行。虚拟环境只需创建一次。

**Windows（PowerShell）**

```powershell
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

**macOS（zsh）**

```zsh
python3.11 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

在 `.env` 中填写 `TUSHARE_TOKEN`，并按实际服务配置修改 `DB_*`、`RABBITMQ_*` 和 `REDIS_*`。

### 3. 初始化数据库

开发环境可直接执行下一节的 FastAPI 启动命令，由应用自动建表。使用 Alembic 管理数据库时，在启动后端前执行迁移。

**Windows（PowerShell）**

```powershell
.\venv\Scripts\python.exe -m alembic upgrade head
```

**macOS（zsh）**

```zsh
./venv/bin/python -m alembic upgrade head
```

### 4. 启动后端服务

在三个终端中分别进入项目根目录，每个终端运行对应的一条命令。Worker 的 `-Q` 需覆盖全部队列。Celery Beat 只启动一个实例，避免重复投递定时任务。

**Windows（PowerShell）**

```powershell
# 终端 1：FastAPI
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload

# 终端 2：Celery Worker
.\venv\Scripts\python.exe -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# 终端 3：Celery Beat
.\venv\Scripts\python.exe -m celery -A app.tasks.celery_app beat -l info
```

**macOS（zsh）**

```zsh
# 终端 1：FastAPI
./venv/bin/python -m uvicorn app.main:app --reload

# 终端 2：Celery Worker
./venv/bin/python -m celery -A app.tasks.celery_app worker -Q history_sync,realtime_feed,news_crawl,model_inference -l info -P solo

# 终端 3：Celery Beat
./venv/bin/python -m celery -A app.tasks.celery_app beat -l info
```

> 队列是否有消费者、任务是否堆积，可在「数据中心 → 数据源」页查看各数据源的上游数据时间；
> 若多个数据源同时显示滞后，优先检查 Worker 是否在运行、`-Q` 是否覆盖全部队列。

Swagger 文档：`http://localhost:8000/docs`

若遇到 `Address already in use`，可先检查占用 `8000` 的进程。若已有 TaianQuant 实例在运行，可直接访问上面的地址。

**Windows（PowerShell）**

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalAddress, LocalPort, OwningProcess
```

**macOS（zsh）**

```zsh
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

如需换端口，在 FastAPI 启动命令末尾加 `--port 8001`，将 `frontend/.env.development` 中的 `VITE_API_PROXY_URL` 改为 `http://127.0.0.1:8001`，再启动或重启前端。Swagger 和下文的 API 命令也要使用同一个后端端口。

### 5. 启动前端

在新终端进入项目根目录。以下命令适用于 PowerShell 和 zsh。

```sh
cd frontend
pnpm install
pnpm dev
```

前端默认地址：`http://localhost:5173`（可在 `frontend/.env.development` 中通过 `VITE_PORT` 自定义端口，默认 `CORS_ORIGINS` 已同时放行 `5173` 与 `3006`）。
首次启动（当库中尚无超级管理员时）会自动初始化管理员账号 `INIT_ADMIN_USERNAME`（默认为 `admin`）：
- 若在 `.env` 配置了 `INIT_ADMIN_PASSWORD`，则使用该密码；
- 若留空，后端启动时会随机生成临时密码并打印在终端日志中，请登录后及时修改。

### 6. 可选扩展（只读 MCP 服务端与 Chrome 采集扩展）

- **只读 MCP 服务端（`app/mcp_server.py`）**：通过 stdio 暴露 14 个只读投研工具（`search_stocks`、`get_stock_daily`、`get_market_emotion_latest`、`get_backtest_result`、`get_latest_stock_analysis`、`get_stock_evidence_pack`、`get_paper_account_shadow` 等），可直接接入 Claude Desktop / Cursor / Antigravity 等客户端：
  ```sh
  ./venv/bin/python -m app.mcp_server
  ```
- **Chrome 抖音采集扩展（`extension/`）**：在 Chrome 扩展管理页加载已解压的 `extension/` 目录，在弹窗中登录 TaianQuant 账号后，即可一键将抖音视频提交至 `/api/v1/news/submit` 进行 AI 摘要与舆情分析。

---

## 数据初始化顺序

首次使用必须按顺序同步，否则关联查询无数据：

### 方式一：前端界面（推荐）

1. 打开「量化交易 → 股票详情」
2. 点击搜索框旁的 **「初始化股票列表」** 按钮（同步全量 `stock_basic`，约 30-60 秒）
3. 进入「数据管理」页面依次触发：日线行情 → 每日指标 → 技术指标

### 方式二：curl 命令

**Windows（PowerShell）**

```powershell
# 1. 股票基础列表（stock_basic）
curl.exe -X POST http://localhost:8000/api/v1/market/sync-stock-list

# 2. 日线行情（stock_daily）—— 耗时较长
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/daily

# 3. 每日指标（stock_daily_basic：PE/PB/换手率/市值）
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/daily_basic

# 4. 技术指标（MA/MACD/RSI/KDJ/BOLL）
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/indicators

# 5. 财务报表（可选）
curl.exe -X POST http://localhost:8000/api/v1/data/trigger/financial
```

查看任务执行状态：

```powershell
curl.exe http://localhost:8000/api/v1/data/task-summary
```

**macOS（zsh）**

```zsh
# 1. 股票基础列表（stock_basic）
curl -X POST http://localhost:8000/api/v1/market/sync-stock-list

# 2. 日线行情（stock_daily）—— 耗时较长
curl -X POST http://localhost:8000/api/v1/data/trigger/daily

# 3. 每日指标（stock_daily_basic：PE/PB/换手率/市值）
curl -X POST http://localhost:8000/api/v1/data/trigger/daily_basic

# 4. 技术指标（MA/MACD/RSI/KDJ/BOLL）
curl -X POST http://localhost:8000/api/v1/data/trigger/indicators

# 5. 财务报表（可选）
curl -X POST http://localhost:8000/api/v1/data/trigger/financial
```

查看任务执行状态：

```zsh
curl http://localhost:8000/api/v1/data/task-summary
```

### 情绪与监控需要的数据

在「数据中心」里依次触发（首次使用把历史一并同步）：

| 任务 | 内容 | 用途 |
|------|------|------|
| `trade_calendar` | 交易日历 | 判断是否开市、「最近一个已收盘的交易日」 |
| `limit_up` | 涨跌停池、开盘啦榜单 | 情绪打分、连板梯队、涨停 / 跌停 / 炸板 / 连板信号 |
| `top_list` | 龙虎榜 | 情绪的结构因子、「龙虎榜上榜」信号 |
| `theme` | 开盘啦题材库 | 题材热度、持仓巡检里的「短线 / 题材」标记 |
| `traders` | 游资名录（每月更新一次，可选） | 龙虎榜营业部对应到游资 |
| `daily`、`daily_basic` | 日线行情、每日指标 | 赚钱效应因子、技术信号、阈值规则、持仓巡检 |

观点共识汇总的是已经采集并完成 AI 分析的社区内容（抖音 / X / 新闻联播，由原有的采集任务产生），没有内容时相应板块为空。

---

## 情绪与监控

入口在侧边栏「情绪与监控」，全部结论由程序按固定规则计算，数据来自本地库，不涉及下单。

### 三个页面

| 页面 | 做什么 | 口径 |
|------|--------|------|
| **市场情绪** | 当日情绪总分（0–100）与周期阶段、因子明细、连板梯队、题材热度、盘前 / 盘后简报、观点共识与次日验证留痕 | 热度 35% + 赚钱效应 40% + 结构 25%，跌停家数扣分；因子先与近 250 个交易日的历史比较再打分，历史不足 60 个交易日或有因子缺数据时置信度最高为「中等」。阶段：冰点 / 修复 / 升温 / 高潮 / 回落 / 退潮 |
| **监控评估** | 维护监控池（自选 / 持仓）与规则；收盘后按日线、涨跌停池、龙虎榜评估每一只标的，结论分为机会 / 风险 / 观察 / 无信号；查看规则触发记录、每个信号在本地历史上的表现 | 20 个信号 + 9 个阈值条件。信号权重是经验值；本地历史（近 250 个交易日）不支持其方向的信号只列出、不计分 |
| **持仓巡检** | 对监控池里「类型为持仓且填了成本价与股数」的标的做四维评分 | 持仓状态 45% + 抗风险 25% + 分散度 20% + 风格匹配 10%，总分由程序加权复算；进取 / 稳健 / 保守三套参考值是经验值 |

监控评估是收盘后的评估，不是盘中监控：结论只在日线、涨跌停池等当天数据同步之后才有意义。

### 定时任务

| 时间（交易日） | 任务 | 产出 |
|------|------|------|
| 07:30（每周一） | 同步交易日历 | `trade_calendar` |
| 18:20 | 同步涨跌停池与开盘啦榜单 | `stock_limit_pool`、`stock_kpl_limit` |
| 18:35 / 18:50 | 同步龙虎榜 / 题材库 | `stock_top_list`、`theme_kpl` |
| 19:10 | 市场情绪快照 | `market_emotion_snapshot` |
| 19:30 | 收盘评估：规则求值、落事件、发摘要与阶段切换提醒 | `monitor_event`、`notify_log` |
| 19:45 | 持仓巡检 | `inspection_snapshot` |
| 08:40 / 20:00 | 盘前 / 盘后观点共识 | `viewpoint_consensus` |
| 20:20 | 共识次日验证 | `viewpoint_check` |
| 08:45 / 20:30 | 推送盘前 / 盘后简报 | `notify_log` |

新增任务后需要重启 Celery Worker 与 Beat 才会加载。

### 通知

「监控评估 → 通知设置」里填飞书 / 钉钉自定义机器人的 Webhook 地址与加签密钥，选择要推送的事件（盘前简报、盘后简报、情绪阶段切换、收盘评估摘要、持仓巡检），先用「发送测试消息」确认能收到。密钥加密后存库，接口不回传。同一条通知不会重复发送；每个渠道的成功、失败与原因都记在通知记录里。

### 单元测试

```sh
./venv/bin/python -m unittest discover -s tests -t .
```

不依赖数据库与外部服务。

---

## 主要 API 路由

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET`  | `/api/v1/market/screener` | 股票筛选器（分页、多条件过滤） |
| `GET`  | `/api/v1/market/industry-list` | 行业列表 |
| `GET`  | `/api/v1/market/stock-detail/{ts_code}` | 股票关键指标 + 最新行情 |
| `GET`  | `/api/v1/market/stock-search?q=关键词` | 股票搜索（代码前缀或名称模糊匹配） |
| `POST` | `/api/v1/market/sync-stock-list` | 批量同步全量 stock_basic（约5000条） |
| `POST` | `/api/v1/market/sync-stock/{ts_code}` | 同步单只股票基础信息 + 日线数据 |
| `GET`  | `/api/v1/market/daily/{ts_code}` | 股票日线行情分页查询 |
| `GET`  | `/api/v1/market/indicators/{ts_code}` | 技术指标查询 |
| `POST` | `/api/v1/market/compute-indicators/{ts_code}` | 触发单只股票技术指标计算 |
| `POST` | `/api/v1/data/trigger/{task_key}` | 手动触发批量数据拉取任务 |
| `GET`  | `/api/v1/data/task-status/{task_id}` | Celery 任务状态查询 |
| `GET`  | `/api/v1/data/sync-logs` | 同步日志分页查询 |
| `GET`  | `/api/v1/data/task-summary` | 各任务最近执行摘要 |
| `GET`  | `/api/v1/monitor/*` | 系统服务健康监控 |
| `GET`  | `/api/v1/short-term/emotion/latest` | 最新市场情绪快照（另有 `emotion`、`emotion/history`、`ladder`、`themes`、`consensus`、`consensus/checks`、`brief`） |
| `GET`  | `/api/v1/monitor-engine/scan` | 评估监控池（只读）；另有监控池与规则的增删改查、`reliability`、`events`、`notify/*`、`inspection/*` |
| `GET`  | `/api/user/list` | 用户列表 |
| `GET`  | `/api/role/list` | 角色列表 |

---

## 项目结构

```
TaianQuant/
├── app/
│   ├── main.py                  # FastAPI 入口，路由注册
│   ├── core/
│   │   ├── config.py            # 配置（pydantic-settings，读取 .env）
│   │   ├── database.py          # 异步数据库引擎 + Session
│   │   └── response.py          # 统一响应格式 ok()
│   ├── models/
│   │   ├── market.py            # ORM 模型（StockBasic / StockDaily /
│   │   │                        #   StockDailyBasic / StockIndicator /
│   │   │                        #   SyncLog / User / Role、交易日历、
│   │   │                        #   涨跌停池、龙虎榜、财务指标等）
│   │   ├── short_term.py        # 涨跌停池、开盘啦榜单与题材、龙虎榜、游资名录、市场情绪快照
│   │   ├── event.py             # 研报、个股资金流、股东增减持、限售解禁、业绩预告与快报
│   │   ├── viewpoint.py         # 观点共识、次日验证
│   │   └── monitor.py           # 监控池、规则、触发事件、通知记录、巡检快照
│   ├── routers/
│   │   ├── auth.py              # 登录 / Token 校验
│   │   ├── market.py            # 行情：筛选器、详情、行业列表
│   │   ├── data.py              # 数据管理：触发任务、日志查询
│   │   ├── indicator.py         # 技术指标查询
│   │   ├── backtest.py          # 回测接口
│   │   ├── system.py            # 用户 / 角色 / 权限 CRUD
│   │   ├── monitor.py           # 系统监控
│   │   ├── short_term.py        # 短线情绪：情绪快照、连板梯队、题材热度、简报、观点共识
│   │   ├── monitor_engine.py    # 监控池与规则、收盘评估、信号可靠性、通知、持仓巡检
│   │   └── task.py              # （旧）任务接口
│   ├── services/
│   │   ├── tushare_service.py   # Tushare 数据拉取封装
│   │   ├── stock_analysis/      # AI 个股分析：证据包（evidence）、校验（validation）、并行编排（graph）、渲染（render）
│   │   ├── short_term_service.py # 涨跌停池 / 龙虎榜 / 题材同步与连板梯队、题材热度
│   │   ├── market_emotion.py    # 市场情绪规则模型
│   │   ├── viewpoint_service.py # 简报、观点共识、次日验证
│   │   ├── monitor_engine.py    # 信号库、规则求值、分级、信号可靠性统计
│   │   ├── notify_service.py    # 飞书 / 钉钉通知与配置
│   │   └── inspection_service.py # 持仓巡检四维评分
│   └── tasks/
│       ├── celery_app.py        # Celery 实例 + Beat 定时配置
│       ├── sync_tasks.py        # 数据同步异步任务
│       ├── short_term_tasks.py  # 交易日历、涨跌停池、龙虎榜、题材、情绪快照
│       ├── viewpoint_tasks.py   # 观点共识、次日验证
│       └── monitor_tasks.py     # 收盘评估、简报推送、持仓巡检
├── tests/                       # 单元测试（python -m unittest discover -s tests -t .）
├── frontend/                    # Vue 3 前端（Art Design Pro）
│   ├── src/
│   │   ├── api/                 # axios 请求封装（quant.ts / data.ts / monitor.ts …）
│   │   ├── views/
│   │   │   ├── quant/           # 量化模块（screener / backtest / stock）
│   │   │   ├── data/            # 数据管理页面
│   │   │   ├── monitor/         # 情绪与监控（emotion / engine / inspection）
│   │   │   └── system/          # 系统管理页面
│   │   └── router/              # 路由配置
│   ├── .env.development         # 开发环境变量（代理到 localhost:8000）
│   └── vite.config.ts
├── alembic/                     # 数据库版本迁移
├── extension/                   # Chrome MV3 扩展（抖音视频一键提交）
├── Dockerfile                   # 后端与 Celery 镜像（Python 3.11 + TA-Lib）
├── docker-compose.yml           # 本地中间件及全栈编排（--profile full）
├── LICENSE                      # MIT 开源协议
├── requirements.txt
└── .env.example                 # 环境变量模板
```

---

## 环境变量说明（`.env`）

完整模板见 [.env.example](.env.example)，关键配置如下：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `TUSHARE_TOKEN` | Tushare Pro Token（同步全市场基础/行情数据必填） | — |
| `DB_HOST` / `DB_PORT` | PostgreSQL + TimescaleDB 主机与端口 | `localhost` / `5432` |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | 数据库账号、密码与库名 | `taianquant` / `taianquant123` / `taianquant` |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` | Redis 地址与库号 | `localhost` / `6379` / `0` |
| `RABBITMQ_HOST` / `RABBITMQ_PORT` / `RABBITMQ_VHOST` | RabbitMQ 地址与虚拟主机 | `localhost` / `5672` / `taianquant` |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | RabbitMQ 账号与密码 | `taianquant` / `taianquant123` |
| `JWT_SECRET_KEY` | JWT 签名密钥（公网部署必改） | 占位默认值 |
| `FIELD_ENCRYPTION_KEY` | 配置中心敏感字段 Fernet 加密密钥（公网部署必改） | 留空降级使用 `JWT_SECRET_KEY` |
| `INIT_ADMIN_USERNAME` | 空库首次启动初始化的超级管理员用户名 | `admin` |
| `INIT_ADMIN_PASSWORD` | 首次启动自动创建超级管理员的初始密码 | 留空随机生成并输出到日志 |
| `API_PORT` / `WEB_PORT` | 全栈 Docker Compose（`--profile full`）宿主机映射端口 | `8000` / `8080` |
| `CORS_ORIGINS` | 允许跨域访问的前端 Origin（逗号分隔） | `http://localhost:5173,...,http://localhost:3006,...` |

---

## 开源协议与致谢

- 本项目基于 [MIT License](LICENSE) 开源。
- 前端脚手架基于 [Art Design Pro](https://github.com/Daymychen/art-design-pro)，图表组件使用 [KLineCharts](https://klinecharts.com/) 与 [Apache ECharts](https://echarts.apache.org/)。
- 欢迎通过 [CONTRIBUTING.md](CONTRIBUTING.md) 了解本地检查与提交规范。

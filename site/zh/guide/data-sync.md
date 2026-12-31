# 数据同步与定时任务

## 推荐首次同步顺序

首次初始化请按顺序同步，确保指标计算、回测与情绪模型均有完整依赖数据：

1. **股票列表（`stock_basic`）**：在 **量化交易 → 股票详情** 点击 **初始化股票列表**，或调用 `POST /api/v1/market/sync-stock-list`。
2. **日线行情与复权因子**：在 **数据中心** 触发 `daily`（同步 `stock_daily` 与 `stock_adj_factor`）或调用 `POST /api/v1/data/trigger/daily`。
3. **每日指标（`stock_daily_basic`）**：同步 PE、PB、市值与自由流通换手率（`POST /api/v1/data/trigger/daily_basic`）。
4. **技术指标（`stock_indicator`）**：计算 MA、EMA、MACD、RSI、KDJ、BOLL、ATR、OBV、CCI、WR、DMI/ADX、BIAS、PSY 与 SuperTrend（`POST /api/v1/data/trigger/indicators`）。
5. **情绪与监控数据**：依次触发 `trade_calendar`、`limit_up`、`top_list` 与 `theme`。

## Celery Beat 定时任务表（北京时间，交易日）

| 时间 | 任务 | 目标表 |
|---|---|---|
| `07:30`（每周一） | 同步交易日历 | `trade_calendar` |
| `18:20` | 同步涨跌停池与开盘啦榜单 | `stock_limit_pool`、`stock_kpl_limit` |
| `18:35` / `18:50` | 同步龙虎榜与题材库 | `stock_top_list`、`theme_kpl` |
| `19:10` | 计算市场情绪快照 | `market_emotion_snapshot` |
| `19:30` | 盘后规则评估与通知推送 | `monitor_event`、`notify_log` |
| `19:45` | 四维持仓巡检快照 | `inspection_snapshot` |
| `08:40` / `20:00` | 盘前 / 盘后观点共识 | `viewpoint_consensus` |
| `20:20` | 观点次日验证 | `viewpoint_check` |
| `08:45` / `20:30` | 推送盘前 / 盘后简报 | `notify_log` |

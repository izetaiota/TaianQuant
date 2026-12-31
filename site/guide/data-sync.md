# Data Sync & Schedule

## Recommended Initial Sync Order

Run the initial sync in sequence so technical indicators, backtests, and emotion scores have required baseline tables:

1. **Stock Universe (`stock_basic`)** — Open **Quant Trading → Stock Detail** and click **Initialize Stock List**, or trigger `POST /api/v1/market/sync-stock-list`.
2. **Daily OHLCV & Adjustment Factors** — Trigger `daily` (`stock_daily` + `stock_adj_factor`) in **Data Center** or `POST /api/v1/data/trigger/daily`.
3. **Daily Valuation Basic (`stock_daily_basic`)** — Syncs PE, PB, market cap, and free-float turnover via `POST /api/v1/data/trigger/daily_basic`.
4. **Technical Indicators (`stock_indicator`)** — Computes MA, EMA, MACD, RSI, KDJ, BOLL, ATR, OBV, CCI, WR, DMI/ADX, BIAS, PSY, and SuperTrend via `POST /api/v1/data/trigger/indicators`.
5. **Emotion & Monitoring Feeds** — Trigger `trade_calendar`, `limit_up`, `top_list`, and `theme` in **Data Center**.

## Celery Beat Schedule (CST, Trading Days)

| Schedule | Task | Output Tables |
|---|---|---|
| `07:30` (Mondays) | Trading calendar sync | `trade_calendar` |
| `18:20` | Limit-up/down & Kaipanla pools | `stock_limit_pool`, `stock_kpl_limit` |
| `18:35` / `18:50` | Dragon-Tiger List & thematic boards | `stock_top_list`, `theme_kpl` |
| `19:10` | Market emotion score snapshot | `market_emotion_snapshot` |
| `19:30` | Post-close monitor rule evaluation | `monitor_event`, `notify_log` |
| `19:45` | 4-dimension portfolio inspection | `inspection_snapshot` |
| `08:40` / `20:00` | Pre/post-market consensus summary | `viewpoint_consensus` |
| `20:20` | Next-day consensus verification | `viewpoint_check` |
| `08:45` / `20:30` | Push briefs (Feishu / DingTalk) | `notify_log` |

# Core Features

## Market Cockpit

- Real-time A-share core index curves and quotes (`000001.SH`, `399001.SZ`, `399006.SZ`, `000688.SH`, `000300.SH`, `000905.SH`).
- Industry & concept board rotation with constituent drill-down and net capital inflow rankings.
- 30 thematic sub-sector chains, institutional/ETF observer tracks, and 24/7 news flashes.

## Screener & Stock Detail

- Multi-criteria filtering over valuation, liquidity, momentum, and preset strategy conditions.
- KLineCharts v10 daily QFQ candlestick view with technical indicator sub-panes and causal structure support/resistance overlays (`P_max`, thrust lows, rebound highs, and price density peaks).

## Strategy Studio, Backtesting & Paper Trading

- **104+ Local Open-Source Factors** with RankIC / ICIR and quintile spread evaluation.
- **Deterministic QFQ Backtest Engine**: T+1 execution constraints, A-share limit-up/down unfillable checks, transaction cost modeling, ADV capacity deferral, and SHA-256 frozen replay snapshots.
- **Thesis Review & Decay FSM**: Lookahead-free `1M / 3M / 6M` milestone evaluation and hysteresis strategy health transitions (`active → monitoring → decayed → disabled`).
- **Paper / Shadow Engine**: `5m` (`StockMinute` aggregation with `StockDaily` fallback) and `1D` portfolio tracking vs shadow benchmark.

## AI Stock Analysis & Chat Workspace

- Parallel analyst agents (Technical, Fundamental, News) with Deep cross-examination and Research Director synthesis.
- All price plans are anchor-offset validated by program code (`stop_loss < entry < target`), exportable as self-contained HTML reports.
- AI Chat supports inline `@stock` context injection, `/` research slash prompts, and custom OpenAI-compatible endpoints configured securely in **Config Center**.

## Emotion, Monitor & 7-Factor + 4+4 Review

- **Market Emotion**: 0–100 score (`35% Heat + 40% Profit Effect + 25% Structure`) mapped across 6 cycle phases.
- **Monitor Engine**: Watchlist & holding evaluation across 20 signals and 9 threshold rules, plus hard veto gates and historical signal hit-rate tracking.
- **Portfolio Inspection & Review Drawer**: 4D portfolio scoring (`45% State + 25% Resilience + 20% Diversification + 10% Style`), A-share reverse-repo calendar alerts, pre-market 7-factor plans, and post-market 3-ledger + 4+4 structured reviews.

## Integrations & Extensions

- **Read-only MCP Server (`./venv/bin/python -m app.mcp_server`)**: Exposes 14 read-only JSON-RPC 2.0 tools over stdio (`search_stocks`, `get_stock_daily`, `get_market_emotion_latest`, `get_backtest_result`, `get_latest_stock_analysis`, `get_stock_evidence_pack`, `get_paper_account_shadow`, etc.) for external AI clients.
- **Chrome Douyin Collector (`extension/`)**: Unpacked MV3 browser extension for authenticating with TaianQuant and submitting Douyin video URLs directly to `/api/v1/news/submit`.

---
layout: home

hero:
  name: TaianQuant
  text: Local-First A-Share Quant & Research
  tagline: China A-share (SSE / SZSE / BSE) market cockpit, QFQ backtesting, 104+ open-source factors, evidence-anchored AI analysis, and 7-Factor + 4+4 trading review.
  image:
    src: /logo.png
    alt: TaianQuant
  actions:
    - theme: brand
      text: Quick Start
      link: /guide/getting-started
    - theme: alt
      text: Core Features
      link: /guide/features
    - theme: alt
      text: 简体中文文档
      link: /zh/

features:
  - title: Real-Time Market Cockpit
    details: Track A-share benchmark indices, industry/concept hotspots, sector constituents, net capital flows, 30 sub-sector chains, and 24/7 news flashes.
  - title: QFQ Backtest & 104+ Factors
    details: Full-market forward-adjusted backtesting with ADV deferral, SHA-256 frozen snapshot replay, 1M/3M/6M lookahead-free review, and 5m/1D Paper-Shadow tracking.
  - title: Zero-Hallucination AI Analysis
    details: Multi-analyst research workflow anchored to local evidence catalogs with programmatic price-plan validation, plus an AI Chat workspace with @stock injection.
  - title: Pre-Market 7-Factor & 4+4 Review
    details: Complete closed-loop discipline ledger linking pre-market 7-factor trade plans, intraday T+1 tracking, post-market 3-ledger + 4+4 reviews, and 4D portfolio inspection.
---

<ShowcaseGallery
  heading="Workspace Preview"
  subtitle="Click any screenshot to inspect full-resolution charts, factor backtests, and market emotion tracking."
  :items="[
    {
      title: 'Market Cockpit',
      tag: 'Real-Time',
      desc: 'Live A-share core index curves, industry & concept sector heatmaps, constituent drill-down, capital flows, and 24/7 news flashes.',
      src: '/screenshots/cockpit.png'
    },
    {
      title: 'QFQ K-Line & Causal Structure',
      tag: 'Charts',
      desc: 'Forward-adjusted daily candlesticks with VOL/MACD subcharts, CYQ average cost line, and causal support/resistance overlays.',
      src: '/screenshots/stock-detail.png'
    },
    {
      title: 'Strategy Backtest & IPS Audit',
      tag: 'Backtest',
      desc: 'Single-stock and multi-factor rotation backtests with Newey-West t-stat, Calmar, equity curve, and frozen replay controls.',
      src: '/screenshots/backtest.png'
    },
    {
      title: 'Market Emotion & Cycle Ladder',
      tag: 'Sentiment',
      desc: 'Daily 0–100 emotion score (Heat, Profit Effect, Structure), 57-day cycle trajectory, factor breakdown, and consecutive limit-up ladder.',
      src: '/screenshots/emotion.png'
    }
  ]"
/>

> [!WARNING]
> **Investment Risk & Compliance Disclaimer**
> 1. **Not Financial Advice**: TaianQuant is strictly for quantitative engineering research, backtesting, and personal trade journaling. It does not constitute investment advice or return guarantees.
> 2. **No Automated Live Orders**: Built-in Paper / Shadow trading is strictly isolated in your local PostgreSQL database and does not connect to any brokerage execution gateway.
> 3. **Third-Party Data Compliance**: Market data modules rely on Tushare Pro, AkShare, and public feeds; obtain your own API credentials and obey each provider's rate limits and Terms of Service.

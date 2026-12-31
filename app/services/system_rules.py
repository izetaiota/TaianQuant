"""系统策略配置与风控配置统一加载器

将「配置中心 / 策略配置」与「配置中心 / 风控配置」存储在 SystemConfig 中，
供回测引擎、持仓巡检、收盘评估与盘前计划统一读取；DB 未配置时安全回退默认常量。
"""
from __future__ import annotations

import json
import logging
from copy import deepcopy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.config import SystemConfig

logger = logging.getLogger(__name__)

STRATEGY_CONFIG_KEY = "STRATEGY_CONFIG"
STRATEGY_CONFIG_GROUP = "strategy"

RISK_CONFIG_KEY = "RISK_CONFIG"
RISK_CONFIG_GROUP = "risk"

DEFAULT_STRATEGY_CONFIG: dict[str, Any] = {
    "adjust_mode": "qfq",
    "fill_mode": "next_open",
    "initial_capital": 1_000_000,
    "commission_rate": 0.00025,
    "min_commission": 5.0,
    "stamp_duty_rate": 0.0005,
    "transfer_fee_rate": 0.00001,
    "slippage": 0.001,
    "min_trades": 30,
    "min_t_stat": 2.0,
    "min_sharpe": 0.8,
    "max_drawdown_limit": 0.25,
    "oos_ratio": 0.20,
    "fractal_left": 3,
    "fractal_right": 2,
    "ai_max_rounds": 4,
}

RISK_PROFILE_PRESETS: dict[str, dict[str, Any]] = {
    "steady": {
        "max_single_pct": 20.0,
        "max_top3_pct": 50.0,
        "min_cash_pct": 40.0,
        "theme_limit_pct": 40.0,
        "max_high_risk_pct": 20.0,
        "max_short_term_pct": 20.0,
        "max_stop_risk_pct": 5.0,
        "risk_budget_pct": 0.5,
        "default_stop_loss_pct": 6.0,
        "min_space_risk_ratio": 2.0,
    },
    "balanced": {
        "max_single_pct": 30.0,
        "max_top3_pct": 70.0,
        "min_cash_pct": 20.0,
        "theme_limit_pct": 50.0,
        "max_high_risk_pct": 40.0,
        "max_short_term_pct": 40.0,
        "max_stop_risk_pct": 8.0,
        "risk_budget_pct": 1.0,
        "default_stop_loss_pct": 8.0,
        "min_space_risk_ratio": 1.5,
    },
    "aggressive": {
        "max_single_pct": 40.0,
        "max_top3_pct": 80.0,
        "min_cash_pct": 5.0,
        "theme_limit_pct": 65.0,
        "max_high_risk_pct": 60.0,
        "max_short_term_pct": 60.0,
        "max_stop_risk_pct": 12.0,
        "risk_budget_pct": 1.5,
        "default_stop_loss_pct": 10.0,
        "min_space_risk_ratio": 1.2,
    },
}

DEFAULT_RISK_CONFIG: dict[str, Any] = {
    "default_profile": "balanced",
    **RISK_PROFILE_PRESETS["balanced"],
    "max_chase_premium_pct": 5.0,
    "veto_gap_open_fade": True,
    "veto_limit_or_halt": True,
    "veto_event_risk": True,
    "halve_in_downturn": True,
    "high_vol_threshold": 60.0,
    "high_corr_threshold": 0.70,
    "deep_loss_threshold": -20.0,
    "daily_drawdown_warn_pct": 2.5,
    "total_drawdown_halt_pct": 15.0,
    "quiet_hours_enabled": True,
    "quiet_start": "23:00",
    "quiet_end": "08:30",
    "urgent_bypass_quiet": True,
}


async def _load_json_config(db: AsyncSession | None, key: str, defaults: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(defaults)
    if db is None:
        return merged
    try:
        row = (await db.execute(select(SystemConfig).where(SystemConfig.key == key))).scalar_one_or_none()
        if row and row.value:
            raw = json.loads(row.value)
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in merged and v is not None:
                        merged[k] = v
    except Exception as exc:
        logger.warning("读取配置 %s 失败，已回退默认常量: %s", key, exc)
    return merged


async def load_strategy_config(db: AsyncSession | None) -> dict[str, Any]:
    return await _load_json_config(db, STRATEGY_CONFIG_KEY, DEFAULT_STRATEGY_CONFIG)


async def load_risk_config(db: AsyncSession | None) -> dict[str, Any]:
    return await _load_json_config(db, RISK_CONFIG_KEY, DEFAULT_RISK_CONFIG)

"""适配器公共辅助 — 数据新鲜度判定。

多数存量数据源没有廉价的上游探活接口（探活即消耗配额/额度），
因此统一采用「落库数据新鲜度」作为健康信号，并把**上游数据自身时间**
（如最新交易日、最新推文时间）作为 upstream_time 暴露出来 —— 这样才能发现
「拉取成功但上游索引滞后」这类问题（参见 twitterapi.io 排查结论）。
"""
from __future__ import annotations

from datetime import date, datetime

from app.services.datasource.base import HealthResult, HealthStatus


def _to_dt(v: date | datetime | None) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v
    return datetime(v.year, v.month, v.day)


def fmt(v: date | datetime | None) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return v.strftime("%Y-%m-%d")


def freshness(
    latest: date | datetime | None,
    *,
    warn_days: float,
    fail_days: float,
    label: str = "数据",
    extra: dict | None = None,
) -> HealthResult:
    """按最新数据时间判定健康状态。

    - 无数据                  → FAILED
    - 距今 > fail_days        → FAILED（上游疑似停更）
    - 距今 > warn_days        → DEGRADED（数据偏旧）
    - 否则                    → OK
    """
    extra = extra or {}
    dt = _to_dt(latest)
    if dt is None:
        return HealthResult(
            status=HealthStatus.FAILED,
            message=f"暂无{label}，请先执行同步",
            extra=extra,
        )

    age_days = (datetime.now() - dt).total_seconds() / 86400
    age_txt = f"{age_days:.1f} 天" if age_days >= 1 else f"{age_days * 24:.1f} 小时"
    extra = {**extra, "age_days": round(age_days, 2)}

    if age_days > fail_days:
        status = HealthStatus.FAILED
        msg = f"{label}已滞后 {age_txt}，超过阈值 {fail_days:g} 天，上游疑似停更"
    elif age_days > warn_days:
        status = HealthStatus.DEGRADED
        msg = f"{label}偏旧（{age_txt}前）"
    else:
        status = HealthStatus.OK
        msg = f"{label}正常（{age_txt}前）"

    return HealthResult(
        status=status,
        message=msg,
        upstream_time=fmt(latest),
        extra=extra,
    )

from datetime import datetime, timezone, timedelta

_CST = timezone(timedelta(hours=8))


def fmt_dt(dt: datetime | None, fmt: str = "%Y-%m-%d %H:%M:%S") -> str | None:
    """将 UTC naive datetime 转换为北京时间(UTC+8)格式化字符串。"""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_CST).strftime(fmt)

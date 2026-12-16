"""响应字段的时间与数值序列化。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

BUSINESS_TZ = timezone(timedelta(hours=8))


def iso(value: datetime | date | None) -> str | None:
    """时间转 ISO-8601 字符串；MySQL DATETIME 按上海时区(+08:00)输出。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=BUSINESS_TZ)
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def number(value: Decimal | float | int | None) -> float | int | None:
    """Decimal 转 float，便于 JSON 输出。"""
    if isinstance(value, Decimal):
        return float(value)
    return value


def flag(value: object) -> bool:
    """MySQL TINYINT(1) 转布尔值。"""
    return bool(value)

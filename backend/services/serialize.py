"""响应字段的时间与数值序列化。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal


def iso(value: datetime | date | None) -> str | None:
    """时间转 ISO-8601 字符串；日期转 YYYY-MM-DD；空值保持 None。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def number(value: Decimal | float | int | None) -> float | int | None:
    """Decimal 转 float，便于 JSON 输出。"""
    if isinstance(value, Decimal):
        return float(value)
    return value

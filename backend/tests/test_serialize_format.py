"""响应序列化：时间与 Decimal 字段输出格式。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from backend.services.serialize import iso, number


def test_iso_formats_datetime_and_date():
    assert iso(None) is None
    assert iso(date(2026, 12, 16)) == "2026-12-16"
    dt = datetime(2026, 12, 16, 8, 30, 5, 123456, tzinfo=timezone.utc)
    assert iso(dt) == "2026-12-16T08:30:05+00:00"


def test_number_converts_decimal_only():
    assert number(Decimal("72.16")) == 72.16
    assert number(None) is None
    assert number(7) == 7

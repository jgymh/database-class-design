"""请求参数校验：长度、类型、枚举、LIKE 通配符转义。"""

from __future__ import annotations

import pytest

from backend.constants import CustomerType, ParcelStatus
from backend.db.errors import ApiError
from backend.services import validation as v


def test_require_str_trims_and_checks_length_and_pattern():
    assert v.require_str({"name": "  测试用户  "}, "name", "姓名") == "测试用户"
    with pytest.raises(ApiError) as err:
        v.require_str({"name": "   "}, "name", "姓名")
    assert err.value.status == 422
    with pytest.raises(ApiError):
        v.require_str({"name": "ab"}, "name", "用户名", min_len=3, pattern=v.USERNAME_RE)
    with pytest.raises(ApiError):
        v.require_str({"name": "中文名"}, "name", "用户名", pattern=v.USERNAME_RE)


def test_optional_str_treats_blank_as_none():
    assert v.optional_str({"major": "   "}, "major", "专业") is None
    assert v.optional_str({}, "major", "专业") is None
    assert v.optional_str({"major": " 计算机 "}, "major", "专业") == "计算机"
    with pytest.raises(ApiError):
        v.optional_str({"phone": "12345"}, "phone", "手机号", pattern=v.PHONE_RE)


def test_require_int_rejects_bool_and_out_of_range():
    assert v.require_int({"area_id": "3"}, "area_id", "区域") == 3
    with pytest.raises(ApiError):
        v.require_int({"area_id": True}, "area_id", "区域")
    with pytest.raises(ApiError):
        v.require_int({"area_id": 0}, "area_id", "区域")
    with pytest.raises(ApiError):
        v.require_int({"area_id": "abc"}, "area_id", "区域")


def test_require_bool_only_accepts_real_bool():
    assert v.require_bool({"is_active": False}, "is_active", "启用状态") is False
    with pytest.raises(ApiError):
        v.require_bool({"is_active": "true"}, "is_active", "启用状态")


def test_require_enum_and_optional_enum_values():
    assert (
        v.require_enum({"customer_type": "STUDENT"}, "customer_type", "用户类型", CustomerType)
        == "STUDENT"
    )
    with pytest.raises(ApiError):
        v.require_enum({"customer_type": "TEACHER"}, "customer_type", "用户类型", CustomerType)
    assert v.optional_enum_value("ALL", "状态", ParcelStatus) is None
    assert v.optional_enum_value("", "状态", ParcelStatus) is None
    assert v.optional_enum_value("WAITING", "状态", ParcelStatus) == "WAITING"
    with pytest.raises(ApiError):
        v.optional_enum_value("LOST", "状态", ParcelStatus)


def test_escape_like_neutralizes_wildcards():
    assert v.escape_like("100%_a\\b") == "100\\%\\_a\\\\b"

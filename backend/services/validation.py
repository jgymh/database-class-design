"""请求参数校验：服务端统一校验长度、类型与枚举，失败返回 422。"""

from __future__ import annotations

import re
from typing import Any

from ..db.errors import ApiError

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
PHONE_RE = re.compile(r"^1[3-9][0-9]{9}$")
SLOT_NO_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}$")


def require_body(data: Any) -> dict:
    """请求体必须是 JSON 对象。"""
    if not isinstance(data, dict):
        raise ApiError(422, "请求体必须为 JSON 对象")
    return data


def require_str(
    data: dict,
    key: str,
    label: str,
    *,
    min_len: int = 1,
    max_len: int = 200,
    pattern: re.Pattern[str] | None = None,
) -> str:
    """取必填字符串并去除首尾空白。"""
    value = data.get(key)
    if not isinstance(value, str):
        raise ApiError(422, f"{label}必须为字符串")
    value = value.strip()
    if len(value) < min_len or len(value) > max_len:
        raise ApiError(422, f"{label}长度须在 {min_len} 到 {max_len} 个字符之间")
    if pattern is not None and not pattern.match(value):
        raise ApiError(422, f"{label}格式不正确")
    return value


def optional_str(
    data: dict,
    key: str,
    label: str,
    *,
    max_len: int = 128,
    pattern: re.Pattern[str] | None = None,
) -> str | None:
    """取可选字符串；空串视为未填写。"""
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ApiError(422, f"{label}必须为字符串")
    value = value.strip()
    if not value:
        return None
    if len(value) > max_len:
        raise ApiError(422, f"{label}长度不能超过 {max_len} 个字符")
    if pattern is not None and not pattern.match(value):
        raise ApiError(422, f"{label}格式不正确")
    return value


def require_int(
    data: dict,
    key: str,
    label: str,
    *,
    min_value: int = 1,
    max_value: int = 2_147_483_647,
) -> int:
    """取必填整数；拒绝布尔值与越界值。"""
    value = data.get(key)
    if isinstance(value, bool) or value is None:
        raise ApiError(422, f"{label}必须为整数")
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if not isinstance(value, int):
        raise ApiError(422, f"{label}必须为整数")
    if value < min_value or value > max_value:
        raise ApiError(422, f"{label}超出允许范围")
    return value


def optional_int(
    value: Any,
    label: str,
    *,
    min_value: int = 1,
    max_value: int = 2_147_483_647,
) -> int | None:
    """解析查询参数中的可选整数。"""
    if value is None or value == "":
        return None
    text = str(value).strip()
    if not text.lstrip("-").isdigit():
        raise ApiError(422, f"{label}必须为整数")
    number = int(text)
    if number < min_value or number > max_value:
        raise ApiError(422, f"{label}超出允许范围")
    return number


def require_bool(data: dict, key: str, label: str) -> bool:
    """取必填布尔值。"""
    value = data.get(key)
    if not isinstance(value, bool):
        raise ApiError(422, f"{label}必须为布尔值")
    return value


def require_enum(data: dict, key: str, label: str, allowed: type) -> str:
    """取必填枚举值，取值来自后端枚举常量。"""
    value = data.get(key)
    values = [member.value for member in allowed]
    if not isinstance(value, str) or value not in values:
        raise ApiError(422, f"{label}不合法")
    return value


def optional_enum_value(value: Any, label: str, allowed: type, *, allow_all=True):
    """解析查询参数中的枚举筛选值。"""
    if value is None or value == "":
        return None
    if allow_all and value == "ALL":
        return None
    values = [member.value for member in allowed]
    if value not in values:
        raise ApiError(422, f"{label}不合法")
    return value


def escape_like(text: str) -> str:
    """转义 LIKE 通配符，调用方仍需使用绑定参数。"""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

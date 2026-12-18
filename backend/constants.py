"""契约第 3、4 节枚举与规则的唯一后端定义；禁止在其他模块散落字面量。"""

from __future__ import annotations

from enum import StrEnum


class ParcelStatus(StrEnum):
    WAITING = "WAITING"
    PICKED_UP = "PICKED_UP"
    RETURNED = "RETURNED"


class ExceptionStatus(StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class AccountRole(StrEnum):
    CUSTOMER = "CUSTOMER"
    STAFF = "STAFF"
    ADMIN = "ADMIN"


class LoginResult(StrEnum):
    SUCCESS = "SUCCESS"
    FAIL_PASSWORD = "FAIL_PASSWORD"
    FAIL_LOCKED = "FAIL_LOCKED"


class CustomerType(StrEnum):
    STUDENT = "STUDENT"
    STAFF_MEMBER = "STAFF_MEMBER"


class ExceptionType(StrEnum):
    DAMAGED = "DAMAGED"
    INFO_ERROR = "INFO_ERROR"
    MISPLACED = "MISPLACED"
    OTHER = "OTHER"


class EventType(StrEnum):
    INBOUND = "INBOUND"
    PICKUP = "PICKUP"
    RETURN = "RETURN"
    EXCEPTION_OPEN = "EXCEPTION_OPEN"
    EXCEPTION_RESOLVE = "EXCEPTION_RESOLVE"


class AuditAction(StrEnum):
    LOGIN = "LOGIN"
    LOGOUT = "LOGOUT"
    PICKUP_VERIFY_FAIL = "PICKUP_VERIFY_FAIL"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    PICKUP = "PICKUP"
    RETURN = "RETURN"
    EXCEPTION_RESOLVE = "EXCEPTION_RESOLVE"


class AuditResult(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILED = "FAILED"


class TargetType(StrEnum):
    PARCEL = "PARCEL"
    ACCOUNT = "ACCOUNT"
    SLOT = "SLOT"
    COMPANY = "COMPANY"
    VIEW = "VIEW"


# 数据库最小权限用户（MySQL 用户账号，非网页登录账号），由 scripts/setup_app_roles.py 配置。
# 每个请求按业务需要选择对应账号连接，事务结束即释放。
DB_ROLE_CUSTOMER = "app_customer"
DB_ROLE_STAFF = "app_staff"
DB_ROLE_STATS = "report_reader"
DB_ROLE_ADMIN = "app_admin"

PASSWORD_ALGO = "argon2id_v1"
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 10
PICKUP_MAX_FAILURES = 5
PICKUP_LOCK_MINUTES = 10
OVERDUE_DAYS = 3
PICKUP_CODE_MIN = 100000
PICKUP_CODE_SPACE = 900000
PICKUP_CODE_LENGTH = 6
PICKUP_CODE_RETRY = 8
MIN_PASSWORD_LENGTH = 8
MAX_PAGE_SIZE = 200


def role_user(database: str, role: str) -> str:
    """默认演示库沿用原账号，其余库按库名隔离账号。最长 26 字符。"""
    import hashlib
    if role not in (DB_ROLE_CUSTOMER, DB_ROLE_STAFF, DB_ROLE_STATS, DB_ROLE_ADMIN):
        raise ValueError("未知数据库角色")
    if database == "campus_parcel":
        return role
    return hashlib.sha256(database.encode()).hexdigest()[:12] + "_" + role

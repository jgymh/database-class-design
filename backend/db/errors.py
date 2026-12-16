"""统一业务异常与 MySQL 错误到契约错误码的映射；不向外部回显 SQL 细节。"""

from __future__ import annotations

import re

import pymysql

TRANSIENT_ERRNOS = {1205, 1213}
_DUPLICATE_KEY_RE = re.compile(r"for key '([^']+)'")


class ApiError(Exception):
    """携带 HTTP 状态码与中文提示的业务异常；commit=True 时先提交已写入的审计日志。"""

    def __init__(self, status: int, message: str, data: dict | None = None, *, commit: bool = False):
        super().__init__(message)
        self.status = status
        self.message = message
        self.data = data
        self.commit = commit
        self.retryable = False


def error_parts(exc: BaseException) -> tuple[int, str]:
    """提取 PyMySQL 异常的 errno 与完整消息。"""
    args = getattr(exc, "args", ())
    errno = 0
    if args and isinstance(args[0], int):
        errno = args[0]
    message = " ".join(str(part) for part in args[1:]) if len(args) > 1 else str(exc)
    return errno, message


def duplicate_key(exc: BaseException) -> str:
    """从 1062 消息中取出约束/索引名（不含表名前缀）。"""
    errno, message = error_parts(exc)
    if errno != 1062:
        return ""
    match = _DUPLICATE_KEY_RE.search(message)
    if not match:
        return ""
    raw = match.group(1)
    return raw.rsplit(".", 1)[-1]


def is_pickup_code_collision(exc: BaseException) -> bool:
    return duplicate_key(exc) == "uq_waiting_pickup_code"


def is_duplicate_key(exc: BaseException, key: str) -> bool:
    return duplicate_key(exc) == key


_DUPLICATE_MESSAGES = {
    "uq_waiting_slot": (409, "货位已被占用，请选择其他货位"),
    "uq_parcel_company_tracking": (409, "该快递公司的运单号已入库，不能重复登记"),
    "uq_waiting_pickup_code": (409, "取件码生成冲突，请重试"),
    "uq_open_exception": (409, "该包裹已有未解决的异常"),
    "uq_account_username": (409, "用户名已存在"),
    "uq_student_customer_student_no": (409, "学号已存在"),
    "uq_staff_customer_staff_no": (409, "教职工工号已存在"),
    "uq_employee_employee_no": (409, "员工工号已存在"),
    "uq_employee_account_id": (409, "该账号已绑定员工信息"),
    "uq_customer_account_id": (409, "该账号已绑定校园用户信息"),
    "uq_courier_company_company_name": (409, "快递公司名称已存在"),
    "uq_storage_area_area_name": (409, "区域名称已存在"),
    "pk_storage_slot": (409, "该区域下货位编号已存在"),
    "PRIMARY:storage_slot": (409, "该区域下货位编号已存在"),
    "uq_pickup_record_parcel_id": (409, "该包裹已有取件记录"),
}


def translate_db_error(exc: BaseException) -> ApiError:
    """按 MySQL errno、约束/索引名与 SIGNAL 消息翻译数据库错误。"""
    errno, message = error_parts(exc)
    if errno in TRANSIENT_ERRNOS:
        error = ApiError(409, "系统繁忙，请重试")
        error.retryable = True
        return error
    if errno == 1062:
        raw_key = _DUPLICATE_KEY_RE.search(message)
        key = duplicate_key(exc) or ""
        table_key = raw_key.group(1) if raw_key else ""
        if key == "PRIMARY" and table_key.startswith("storage_slot"):
            key = "PRIMARY:storage_slot"
        if key in _DUPLICATE_MESSAGES:
            status, text = _DUPLICATE_MESSAGES[key]
            return ApiError(status, text)
        if "Slot occupied" in message:
            return ApiError(409, "货位已被占用，请选择其他货位")
        return ApiError(409, "数据已存在或发生冲突")
    if errno == 1451:
        return ApiError(409, "该数据已被业务记录引用，无法删除")
    if errno == 1452:
        return ApiError(422, "引用的数据不存在或已失效")
    if errno == 3819:
        if "Slot disabled" in message:
            return ApiError(409, "货位已停用，无法入库")
        return ApiError(409, "数据状态不符合业务约束")
    if errno == 1644:
        # 存储过程/触发器 SIGNAL SQLSTATE '45000'：按消息映射业务错误。
        if "Unresolved exception blocks pickup" in message:
            return ApiError(409, "该包裹存在未解决异常，暂不能取件")
        if "Parcel is not waiting" in message:
            return ApiError(409, "包裹当前状态不可办理取件")
        if "Slot disabled" in message:
            return ApiError(409, "货位已停用，无法入库")
        if "Slot occupied" in message:
            return ApiError(409, "货位已被占用，请选择其他货位")
        if "Slot not found" in message:
            return ApiError(404, "货位不存在")
        if "Parcel not found" in message:
            return ApiError(404, "包裹不存在")
        if "Inactive or invalid employee" in message:
            return ApiError(403, "无权执行该操作")
        return ApiError(409, "数据状态不符合业务约束")
    if errno in (1044, 1142):
        return ApiError(403, "无权执行该操作")
    if errno == 1048:
        return ApiError(422, "缺少必填字段")
    if errno in (1406, 1264):
        return ApiError(422, "字段内容超出长度或范围")
    return ApiError(500, "服务器内部错误")


def is_transient(exc: BaseException) -> bool:
    errno, message = error_parts(exc)
    return errno in TRANSIENT_ERRNOS or "Deadlock found" in message


def is_db_error(exc: BaseException) -> bool:
    return isinstance(exc, pymysql.MySQLError)

"""统一业务异常与数据库错误到契约错误码的映射；不向外部回显 SQL 细节。"""

from __future__ import annotations

import psycopg

TRANSIENT_SQLSTATES = {"40P01", "40001"}


class ApiError(Exception):
    """携带 HTTP 状态码与中文提示的业务异常；commit=True 时先提交已写入的审计日志。"""

    def __init__(self, status: int, message: str, data: dict | None = None, *, commit: bool = False):
        super().__init__(message)
        self.status = status
        self.message = message
        self.data = data
        self.commit = commit
        self.retryable = False


def _diag(exc: psycopg.Error) -> tuple[str, str, str]:
    diag = exc.diag
    if diag is None:
        return "", "", ""
    # 外键 RESTRICT 的 "still referenced" 出现在 message_detail 中，合并用于匹配。
    message = " ".join(
        part for part in (diag.message_primary, diag.message_detail) if part
    ) or str(exc)
    return (
        (diag.sqlstate or exc.sqlstate or ""),
        (diag.constraint_name or ""),
        message,
    )


def translate_db_error(exc: psycopg.Error) -> ApiError:
    """按约束名与 SQLSTATE 翻译数据库错误，返回带中文提示的 ApiError。"""
    state, constraint, message = _diag(exc)
    if state in TRANSIENT_SQLSTATES:
        error = ApiError(409, "系统繁忙，请重试")
        error.retryable = True
        return error
    if state == "P0002":
        if "Slot" in message:
            return ApiError(404, "货位不存在")
        if "Parcel" in message:
            return ApiError(404, "包裹不存在")
        return ApiError(404, "请求的数据不存在")
    if state == "23505":
        mapping = {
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
            "uq_pickup_record_parcel_id": (409, "该包裹已有取件记录"),
        }
        if constraint in mapping:
            status, text = mapping[constraint]
            return ApiError(status, text)
        if "Slot occupied" in message:
            return ApiError(409, "货位已被占用，请选择其他货位")
        return ApiError(409, "数据已存在或发生冲突")
    if state == "23514":
        if "Unresolved exception blocks pickup" in message:
            return ApiError(409, "该包裹存在未解决异常，暂不能取件")
        if "Parcel is not waiting" in message:
            return ApiError(409, "包裹当前状态不可办理取件")
        if "Slot disabled" in message:
            return ApiError(409, "货位已停用，无法入库")
        return ApiError(409, "数据状态不符合业务约束")
    if state == "23503":
        if "still referenced" in message:
            return ApiError(409, "该数据已被业务记录引用，无法删除")
        return ApiError(422, "引用的数据不存在或已失效")
    if state == "23502":
        return ApiError(422, "缺少必填字段")
    if state == "42501":
        return ApiError(403, "无权执行该操作")
    if state == "0A000":
        return ApiError(500, "服务器内部错误")
    return ApiError(500, "服务器内部错误")

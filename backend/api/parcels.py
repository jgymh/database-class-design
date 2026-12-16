"""工作人员包裹接口：入库、检索、详情、取件核验、退回与异常登记。"""

from __future__ import annotations

from flask import Blueprint, g, request

from ..constants import AccountRole, ExceptionType, ParcelStatus
from ..db.errors import ApiError
from ..services import exception_service, parcel_service
from ..services.validation import (
    SLOT_NO_RE,
    optional_enum_value,
    optional_int,
    optional_str,
    require_enum,
    require_int,
    require_str,
)
from .common import (
    client_ip,
    current_employee_id,
    get_db,
    get_limiter,
    get_settings,
    json_body,
    ok,
    parse_limit,
    require_roles,
)

bp = Blueprint("parcels", __name__, url_prefix="/api/parcels")


@bp.get("")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def list_parcels():
    """多条件检索：company_id、tracking_no、customer（姓名或用户编号）、status、limit。"""
    args = request.args
    company_id = optional_int(args.get("company_id"), "快递公司编号")
    tracking_no = optional_str({"tracking_no": args.get("tracking_no")}, "tracking_no", "运单号", max_len=64)
    customer = optional_str({"customer": args.get("customer")}, "customer", "收件人关键字", max_len=64)
    status = optional_enum_value(args.get("status"), "包裹状态", ParcelStatus)
    data = parcel_service.list_parcels(
        get_db(),
        company_id=company_id,
        tracking_no=tracking_no,
        customer=customer,
        status=status,
        limit=parse_limit(50),
    )
    return ok(data)


@bp.post("")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def inbound_parcel():
    """入库并分配货位；返回本次生成的取件码明文（仅此一次）。"""
    data = json_body()
    company_id = require_int(data, "company_id", "快递公司")
    tracking_no = require_str(data, "tracking_no", "运单号", min_len=1, max_len=64)
    customer_id = require_int(data, "customer_id", "收件人")
    area_id = require_int(data, "area_id", "货位区域")
    slot_no = require_str(data, "slot_no", "货位编号", min_len=1, max_len=16, pattern=SLOT_NO_RE)
    result = parcel_service.inbound_parcel(
        get_db(),
        get_settings(),
        company_id=company_id,
        tracking_no=tracking_no,
        customer_id=customer_id,
        area_id=area_id,
        slot_no=slot_no,
        employee_id=current_employee_id(),
    )
    return ok(result, "入库成功")


@bp.get("/<int:parcel_id>")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def parcel_detail(parcel_id: int):
    """包裹详情：基础信息、取件记录、异常与事件时间线。"""
    return ok(parcel_service.get_parcel_detail(get_db(), parcel_id))


@bp.post("/<int:parcel_id>/pickup")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def pickup(parcel_id: int):
    """核验取件码后办理取件；连续失败 5 次锁定该包裹核验 10 分钟。"""
    data = json_body()
    code = data.get("pickup_code")
    if not isinstance(code, str) or not (1 <= len(code.strip()) <= 16):
        raise ApiError(422, "取件码必须为 1 到 16 个字符的字符串")
    settings = get_settings()
    if not get_limiter().allow(
        f"pickup:{g.account['account_id']}", settings.pickup_rate_limit, window_seconds=60
    ):
        raise ApiError(429, "取件核验请求过于频繁，请稍后再试")
    result = parcel_service.verify_and_complete_pickup(
        get_db(),
        settings,
        parcel_id=parcel_id,
        pickup_code=code,
        employee_id=current_employee_id(),
        account_id=g.account["account_id"],
        ip=client_ip(),
    )
    return ok(result, "取件成功")


@bp.post("/<int:parcel_id>/return")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def return_parcel(parcel_id: int):
    """退回待取包裹并记录原因。"""
    data = json_body()
    reason = require_str(data, "reason", "退回原因", min_len=1, max_len=200)
    result = parcel_service.return_parcel(
        get_db(),
        parcel_id=parcel_id,
        reason=reason,
        employee_id=current_employee_id(),
        account_id=g.account["account_id"],
        ip=client_ip(),
    )
    return ok(result, "包裹已退回")


@bp.post("/<int:parcel_id>/exceptions")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def open_exception(parcel_id: int):
    """登记包裹异常（OPEN 状态阻断取件）。"""
    data = json_body()
    exception_type = require_enum(data, "exception_type", "异常类型", ExceptionType)
    description = require_str(data, "description", "异常说明", min_len=1, max_len=500)
    result = exception_service.open_exception(
        get_db(),
        parcel_id=parcel_id,
        exception_type=exception_type,
        description=description,
        employee_id=current_employee_id(),
    )
    return ok(result, "异常已登记")

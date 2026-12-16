"""异常记录查询与解决接口。"""

from __future__ import annotations

from flask import Blueprint, g, request

from ..constants import AccountRole, ExceptionStatus
from ..services import exception_service
from ..services.validation import optional_enum_value, optional_int, require_str
from .common import (
    client_ip,
    current_employee_id,
    get_db,
    json_body,
    ok,
    parse_limit,
    require_roles,
)

bp = Blueprint("exceptions", __name__, url_prefix="/api")


@bp.get("/exceptions")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def list_exceptions():
    """异常列表：status 支持 OPEN/RESOLVED/ALL，parcel_id 可精确定位。"""
    status = optional_enum_value(request.args.get("status"), "异常状态", ExceptionStatus)
    parcel_id = optional_int(request.args.get("parcel_id"), "包裹编号")
    data = exception_service.list_exceptions(
        get_db(), status=status, parcel_id=parcel_id, limit=parse_limit(100)
    )
    return ok(data)


@bp.post("/exceptions/<int:exception_id>/resolve")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def resolve_exception(exception_id: int):
    """解决异常并填写处理说明；已解决异常重复处理返回 409。"""
    data = json_body()
    resolution = require_str(data, "resolution", "处理说明", min_len=1, max_len=500)
    result = exception_service.resolve_exception(
        get_db(),
        exception_id=exception_id,
        resolution=resolution,
        employee_id=current_employee_id(),
        account_id=g.account["account_id"],
        ip=client_ip(),
    )
    return ok(result, "异常已解决")

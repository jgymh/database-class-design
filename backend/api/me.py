"""客户本人包裹接口（仅 CUSTOMER 角色，会话决定 customer_id）。"""

from __future__ import annotations

from flask import Blueprint, g, request

from ..constants import AccountRole, ParcelStatus
from ..services import customer_service
from ..services.validation import optional_enum_value
from .common import (
    client_ip,
    current_customer_id,
    get_db,
    get_settings,
    ok,
    require_roles,
)

bp = Blueprint("me", __name__, url_prefix="/api/me")


@bp.get("/parcels")
@require_roles(AccountRole.CUSTOMER)
def my_parcels():
    """本人包裹列表；支持 status 筛选（ALL 或留空为全部）。"""
    status = optional_enum_value(request.args.get("status"), "包裹状态", ParcelStatus)
    data = customer_service.list_my_parcels(
        get_db(), get_settings(), customer_id=current_customer_id(), status=status
    )
    return ok(data)


@bp.get("/parcels/<int:parcel_id>")
@require_roles(AccountRole.CUSTOMER)
def my_parcel_detail(parcel_id: int):
    """本人包裹详情；访问他人包裹返回 403 并写越权审计。"""
    data = customer_service.get_my_parcel(
        get_db(),
        get_settings(),
        customer_id=current_customer_id(),
        parcel_id=parcel_id,
        account_id=g.account["account_id"],
        ip=client_ip(),
    )
    return ok(data)

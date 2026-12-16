"""表单下拉数据接口。"""

from __future__ import annotations

from flask import Blueprint

from ..constants import AccountRole
from ..services import admin_service
from .common import get_db, ok, require_roles

bp = Blueprint("reference", __name__, url_prefix="/api/reference")


@bp.get("/options")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def options():
    """快递公司、用户、区域与货位占用的下拉选项。"""
    return ok(admin_service.reference_options(get_db()))

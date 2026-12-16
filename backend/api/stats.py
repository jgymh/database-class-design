"""统计分析接口：视图查询与只读统计角色演示。"""

from __future__ import annotations

from flask import Blueprint

from ..constants import AccountRole
from ..services import stats_service
from .common import get_db, ok, require_roles

bp = Blueprint("stats", __name__, url_prefix="/api/statistics")


@bp.get("/overview")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def overview():
    return ok(stats_service.overview(get_db()))


@bp.get("/companies")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def companies():
    return ok(stats_service.companies(get_db()))


@bp.get("/monthly")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def monthly():
    return ok(stats_service.monthly(get_db()))


@bp.get("/occupancy")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def occupancy():
    return ok(stats_service.occupancy(get_db()))


@bp.get("/overdue")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def overdue():
    return ok(stats_service.overdue(get_db()))


@bp.get("/security")
@require_roles(AccountRole.STAFF, AccountRole.ADMIN)
def security():
    return ok(stats_service.security(get_db()))

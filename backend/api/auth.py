"""登录/退出/会话信息接口。"""

from __future__ import annotations

import secrets

from flask import Blueprint, g, session

from ..constants import AccountRole
from ..db.errors import ApiError
from ..services import auth_service
from .common import (
    client_ip,
    get_db,
    get_limiter,
    get_settings,
    json_body,
    ok,
    require_roles,
    user_agent,
)
from ..services.validation import require_str

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _profile(account: dict) -> dict:
    return {
        "account_id": account["account_id"],
        "username": account["username"],
        "role": account["role"],
        "display_name": account["display_name"],
        "customer_id": account["customer_id"],
        "employee_id": account["employee_id"],
        "employee_no": account.get("employee_no"),
        "csrf_token": session.get("csrf_token"),
    }


@bp.post("/login")
def login():
    """校验用户名与口令并建立会话；登录接口不需要 CSRF 令牌。"""
    settings = get_settings()
    if not get_limiter().allow(
        f"login:{client_ip()}", settings.login_rate_limit, window_seconds=60
    ):
        raise ApiError(429, "登录请求过于频繁，请稍后再试")
    data = json_body()
    username = require_str(data, "username", "用户名", min_len=1, max_len=64)
    password = data.get("password")
    if not isinstance(password, str) or not (1 <= len(password) <= 128):
        raise ApiError(422, "口令必须为 1 到 128 个字符的字符串")
    user = auth_service.login(
        get_db(),
        settings,
        username=username,
        password=password,
        ip=client_ip(),
        user_agent=user_agent(),
    )
    session.clear()
    session.permanent = True
    session["account_id"] = user["account_id"]
    session["csrf_token"] = secrets.token_urlsafe(32)
    payload = {
        "account_id": user["account_id"],
        "username": user["username"],
        "role": user["role"],
        "display_name": user["display_name"],
        "customer_id": user["customer_id"],
        "employee_id": user["employee_id"],
        "csrf_token": session["csrf_token"],
    }
    return ok(payload, "登录成功")


@bp.post("/logout")
@require_roles()
def logout():
    """退出登录：写 LOGOUT 审计并清除会话。"""
    auth_service.logout(
        get_db(), account_id=g.account["account_id"], ip=client_ip()
    )
    session.clear()
    return ok({"logged_out": True}, "已退出登录")


@bp.get("/me")
@require_roles()
def me():
    """返回当前会话身份与 CSRF 令牌，供前端刷新页面后恢复状态。"""
    return ok(_profile(g.account))

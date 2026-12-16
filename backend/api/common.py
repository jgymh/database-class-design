"""API 公共工具：统一响应、会话鉴权、角色校验、CSRF 校验与越权审计。"""

from __future__ import annotations

import hmac
from functools import wraps

from flask import current_app, g, jsonify, request, session

from ..constants import MAX_PAGE_SIZE, TargetType
from ..db.errors import ApiError
from ..services import auth_service
from ..services.rate_limit import RateLimiter
from ..services.validation import optional_int


def get_db():
    """当前应用注入的 Database 实例。"""
    return current_app.extensions["parcel_db"]


def get_settings():
    """当前应用注入的 Settings 实例。"""
    return current_app.extensions["parcel_settings"]


def get_limiter() -> RateLimiter:
    """当前应用注入的进程内限流器。"""
    return current_app.extensions["parcel_limiter"]


def ok(data=None, message: str = "ok"):
    """统一成功响应：{code: 0, data, message}。"""
    return jsonify({"code": 0, "data": data, "message": message})


def client_ip() -> str | None:
    """仅信任直连地址，不读取可伪造的转发头。"""
    return request.remote_addr


def user_agent() -> str:
    return (request.headers.get("User-Agent") or "")[:300]


def json_body() -> dict:
    """解析 JSON 对象请求体，否则返回 422。"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(422, "请求体必须为 JSON 对象")
    return data


def parse_limit(default: int = 50) -> int:
    """解析分页 limit，范围 1..200。"""
    value = optional_int(request.args.get("limit"), "每页数量", min_value=1, max_value=MAX_PAGE_SIZE)
    return default if value is None else value


def parse_offset() -> int:
    """解析分页 offset。"""
    value = optional_int(request.args.get("offset"), "偏移量", min_value=0, max_value=10_000_000)
    return 0 if value is None else value


def current_employee_id() -> int:
    """当前登录账号对应的员工编号；未绑定时拒绝。"""
    employee_id = g.account.get("employee_id")
    if employee_id is None:
        raise ApiError(403, "当前账号未绑定员工信息")
    return employee_id


def current_customer_id() -> int:
    """当前登录账号对应的校园用户编号；未绑定时拒绝。"""
    customer_id = g.account.get("customer_id")
    if customer_id is None:
        raise ApiError(403, "当前账号未绑定校园用户信息")
    return customer_id


def _audit_target(req) -> tuple[str, int | None]:
    """根据请求路径推断越权审计的目标类型与编号。"""
    parts = [part for part in req.path.split("/") if part]
    target_id = None
    for part in reversed(parts):
        if part.isdigit():
            target_id = int(part)
            break
    path = req.path.lower()
    if "courier_compan" in path or "companies" in path:
        target_type = TargetType.COMPANY.value
    elif "storage_slot" in path or "storage_area" in path or "slot" in path:
        target_type = TargetType.SLOT.value
    elif "parcel" in path or "exception" in path or "pickup" in path or "return" in path:
        target_type = TargetType.PARCEL.value
    elif "statistic" in path:
        target_type = TargetType.VIEW.value
    else:
        target_type = TargetType.ACCOUNT.value
    return target_type, target_id


def require_roles(*roles):
    """会话鉴权装饰器：校验登录态、CSRF（写方法）与角色；越权写 PERMISSION_DENIED 审计。"""
    allowed = {
        role.value if hasattr(role, "value") else str(role)
        for role in roles
    }

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            db = get_db()
            account_id = session.get("account_id")
            if not isinstance(account_id, int):
                raise ApiError(401, "请先登录")
            account = auth_service.load_session_account(db, account_id)
            if account is None or not account["is_active"] or account["is_locked"]:
                session.clear()
                raise ApiError(401, "登录状态已失效，请重新登录")
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                expected = session.get("csrf_token")
                provided = request.headers.get("X-CSRF-Token", "")
                if (
                    not isinstance(expected, str)
                    or not expected
                    or not hmac.compare_digest(expected, provided)
                ):
                    raise ApiError(403, "请求校验失败，请刷新页面后重试")
            if allowed and account["role"] not in allowed:
                target_type, target_id = _audit_target(request)
                db.audit_denied(
                    actor_account_id=account_id,
                    target_type=target_type,
                    target_id=target_id,
                    detail=(
                        f"角色 {account['role']} 访问 {request.method} {request.path} 被拒绝"
                    ),
                    ip=client_ip(),
                )
                raise ApiError(403, "无权执行该操作")
            g.account = account
            return view(*args, **kwargs)

        return wrapper

    return decorator

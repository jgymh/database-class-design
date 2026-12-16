"""管理员接口：基础数据维护与审计查询（仅 ADMIN 角色）。"""

from __future__ import annotations

from flask import Blueprint, g, request

from ..constants import (
    MIN_PASSWORD_LENGTH,
    AccountRole,
    AuditAction,
    AuditResult,
    CustomerType,
    LoginResult,
    TargetType,
)
from ..db.errors import ApiError
from ..services import admin_service, audit_service
from ..services.validation import (
    PHONE_RE,
    SLOT_NO_RE,
    USERNAME_RE,
    optional_enum_value,
    optional_int,
    optional_str,
    require_bool,
    require_enum,
    require_int,
    require_str,
)
from .common import get_db, json_body, ok, parse_limit, parse_offset, require_roles

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _password(data: dict) -> str:
    value = data.get("password")
    if not isinstance(value, str) or not (MIN_PASSWORD_LENGTH <= len(value) <= 128):
        raise ApiError(422, f"口令长度须在 {MIN_PASSWORD_LENGTH} 到 128 个字符之间")
    return value


# ---------- 校园用户 ----------


@bp.get("/customers")
@require_roles(AccountRole.ADMIN)
def list_customers():
    keyword = optional_str(
        {"keyword": request.args.get("keyword")}, "keyword", "关键字", max_len=64
    )
    return ok(admin_service.list_customers(get_db(), keyword=keyword))


@bp.post("/customers")
@require_roles(AccountRole.ADMIN)
def create_customer():
    """创建学生或教职工用户：账号、用户与子类记录在同一事务写入。"""
    data = json_body()
    username = require_str(data, "username", "用户名", min_len=3, max_len=64, pattern=USERNAME_RE)
    password = _password(data)
    name = require_str(data, "name", "姓名", min_len=1, max_len=64)
    phone = require_str(data, "phone", "手机号", min_len=1, max_len=11, pattern=PHONE_RE)
    customer_type = require_enum(data, "customer_type", "用户类型", CustomerType)
    if customer_type == CustomerType.STUDENT.value:
        student_no = require_str(data, "student_no", "学号", min_len=1, max_len=32)
        major = optional_str(data, "major", "专业", max_len=64)
        staff_no = None
        department = None
    else:
        staff_no = require_str(data, "staff_no", "教职工工号", min_len=1, max_len=32)
        department = optional_str(data, "department", "部门", max_len=64)
        student_no = None
        major = None
    result = admin_service.create_customer(
        get_db(),
        username=username,
        password=password,
        name=name,
        phone=phone,
        customer_type=customer_type,
        student_no=student_no,
        major=major,
        staff_no=staff_no,
        department=department,
    )
    return ok(result, "用户已创建")


@bp.patch("/customers/<int:customer_id>")
@require_roles(AccountRole.ADMIN)
def update_customer(customer_id: int):
    data = json_body()
    fields: dict[str, str] = {}
    if "name" in data:
        fields["name"] = require_str(data, "name", "姓名", min_len=1, max_len=64)
    if "phone" in data:
        fields["phone"] = require_str(
            data, "phone", "手机号", min_len=1, max_len=11, pattern=PHONE_RE
        )
    result = admin_service.update_customer(get_db(), customer_id=customer_id, fields=fields)
    return ok(result, "用户已更新")


# ---------- 员工与账号 ----------


@bp.get("/employees")
@require_roles(AccountRole.ADMIN)
def list_employees():
    return ok(admin_service.list_employees(get_db()))


@bp.post("/employees")
@require_roles(AccountRole.ADMIN)
def create_employee():
    """创建员工：账号（STAFF/ADMIN）与员工记录在同一事务写入。"""
    data = json_body()
    username = require_str(data, "username", "用户名", min_len=3, max_len=64, pattern=USERNAME_RE)
    password = _password(data)
    role = require_enum(data, "role", "角色", AccountRole)
    employee_no = require_str(data, "employee_no", "员工工号", min_len=1, max_len=32)
    name = require_str(data, "name", "姓名", min_len=1, max_len=64)
    phone = optional_str(data, "phone", "手机号", max_len=11, pattern=PHONE_RE)
    result = admin_service.create_employee(
        get_db(),
        username=username,
        password=password,
        role=role,
        employee_no=employee_no,
        name=name,
        phone=phone,
    )
    return ok(result, "员工已创建")


@bp.post("/accounts/<int:account_id>/status")
@require_roles(AccountRole.ADMIN)
def set_account_status(account_id: int):
    data = json_body()
    is_active = require_bool(data, "is_active", "启用状态")
    result = admin_service.set_account_active(
        get_db(),
        account_id=account_id,
        is_active=is_active,
        actor_account_id=g.account["account_id"],
    )
    return ok(result, "账号状态已更新")


# ---------- 快递公司 ----------


@bp.get("/courier_companies")
@require_roles(AccountRole.ADMIN)
def list_companies():
    return ok(admin_service.list_companies(get_db()))


@bp.post("/courier_companies")
@require_roles(AccountRole.ADMIN)
def create_company():
    data = json_body()
    company_name = require_str(data, "company_name", "快递公司名称", min_len=1, max_len=64)
    contact_phone = optional_str(data, "contact_phone", "联系电话", max_len=20)
    result = admin_service.create_company(
        get_db(), company_name=company_name, contact_phone=contact_phone
    )
    return ok(result, "快递公司已创建")


@bp.patch("/courier_companies/<int:company_id>")
@require_roles(AccountRole.ADMIN)
def update_company(company_id: int):
    data = json_body()
    company_name = require_str(data, "company_name", "快递公司名称", min_len=1, max_len=64)
    contact_phone = optional_str(data, "contact_phone", "联系电话", max_len=20)
    result = admin_service.update_company(
        get_db(),
        company_id=company_id,
        company_name=company_name,
        contact_phone=contact_phone,
    )
    return ok(result, "快递公司已更新")


@bp.delete("/courier_companies/<int:company_id>")
@require_roles(AccountRole.ADMIN)
def delete_company(company_id: int):
    return ok(admin_service.delete_company(get_db(), company_id=company_id), "快递公司已删除")


# ---------- 区域与货位 ----------


@bp.get("/storage_areas")
@require_roles(AccountRole.ADMIN)
def list_areas():
    return ok(admin_service.list_areas(get_db()))


@bp.post("/storage_areas")
@require_roles(AccountRole.ADMIN)
def create_area():
    data = json_body()
    area_name = require_str(data, "area_name", "区域名称", min_len=1, max_len=32)
    location_description = optional_str(
        data, "location_description", "位置说明", max_len=128
    )
    result = admin_service.create_area(
        get_db(), area_name=area_name, location_description=location_description
    )
    return ok(result, "区域已创建")


@bp.get("/storage_slots")
@require_roles(AccountRole.ADMIN)
def list_slots():
    area_id = optional_int(request.args.get("area_id"), "区域编号")
    return ok(admin_service.list_slots(get_db(), area_id=area_id))


@bp.post("/storage_slots")
@require_roles(AccountRole.ADMIN)
def create_slot():
    data = json_body()
    area_id = require_int(data, "area_id", "区域")
    slot_no = require_str(data, "slot_no", "货位编号", min_len=1, max_len=16, pattern=SLOT_NO_RE)
    result = admin_service.create_slot(get_db(), area_id=area_id, slot_no=slot_no)
    return ok(result, "货位已创建")


@bp.patch("/storage_slots/<int:area_id>/<slot_no>")
@require_roles(AccountRole.ADMIN)
def set_slot_enabled(area_id: int, slot_no: str):
    data = json_body()
    is_enabled = require_bool(data, "is_enabled", "启用状态")
    result = admin_service.set_slot_enabled(
        get_db(), area_id=area_id, slot_no=slot_no, is_enabled=is_enabled
    )
    return ok(result, "货位状态已更新")


# ---------- 审计查询 ----------


@bp.get("/audit_logs")
@require_roles(AccountRole.ADMIN)
def list_audit_logs():
    args = request.args
    action = optional_enum_value(args.get("action"), "审计动作", AuditAction)
    result = optional_enum_value(args.get("result"), "审计结果", AuditResult)
    target_type = optional_enum_value(args.get("target_type"), "目标类型", TargetType)
    actor = optional_str({"actor": args.get("actor")}, "actor", "操作者关键字", max_len=64)
    data = audit_service.list_audit_logs(
        get_db(),
        action=action,
        result=result,
        target_type=target_type,
        actor=actor,
        limit=parse_limit(50),
        offset=parse_offset(),
    )
    return ok(data)


@bp.get("/audit_logs/verify")
@require_roles(AccountRole.ADMIN)
def verify_audit_logs():
    """校验审计哈希链完整性。"""
    return ok(audit_service.verify_audit_chain(get_db()))


@bp.get("/login_attempts")
@require_roles(AccountRole.ADMIN)
def list_login_attempts():
    args = request.args
    username = optional_str(
        {"username": args.get("username")}, "username", "用户名关键字", max_len=64
    )
    result = optional_enum_value(args.get("result"), "登录结果", LoginResult)
    data = audit_service.list_login_attempts(
        get_db(),
        username=username,
        result=result,
        limit=parse_limit(50),
        offset=parse_offset(),
    )
    return ok(data)

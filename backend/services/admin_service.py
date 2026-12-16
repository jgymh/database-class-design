"""管理员基础数据维护与联调下拉选项：账号/用户/员工、快递公司、区域与货位。"""

from __future__ import annotations

from ..constants import (
    DB_ROLE_ADMIN,
    DB_ROLE_STAFF,
    OVERDUE_DAYS,
    PASSWORD_ALGO,
    AccountRole,
    CustomerType,
    ParcelStatus,
)
from ..db.connection import Database
from ..db.errors import ApiError
from .crypto import hash_password
from .serialize import flag
from .validation import escape_like


def _mask(phone: str | None) -> str | None:
    if not phone:
        return None
    return phone[:3] + "****" + phone[-4:]


def _customer_row(row: dict) -> dict:
    return {
        "customer_id": row["customer_id"],
        "account_id": row["account_id"],
        "username": row["username"],
        "is_active": flag(row["is_active"]),
        "name": row["name"],
        "masked_phone": row["masked_phone"],
        "customer_type": row["customer_type"],
        "student_no": row["student_no"],
        "major": row["major"],
        "staff_no": row["staff_no"],
        "department": row["department"],
        "parcel_count": row["parcel_count"],
    }


_CUSTOMER_SELECT = """
    SELECT c.customer_id, c.account_id, a.username, a.is_active, c.name,
           CONCAT(LEFT(c.phone, 3), '****', RIGHT(c.phone, 4)) AS masked_phone,
           c.customer_type, sc.student_no, sc.major, st.staff_no, st.department,
           (SELECT COUNT(*) FROM parcel AS p WHERE p.customer_id = c.customer_id) AS parcel_count
    FROM customer AS c
    JOIN account AS a ON a.account_id = c.account_id
    LEFT JOIN student_customer AS sc ON sc.customer_id = c.customer_id
    LEFT JOIN staff_customer AS st ON st.customer_id = c.customer_id
"""


def list_customers(db: Database, *, keyword: str | None = None) -> dict:
    """查询校园用户（含账号状态与学号/工号），手机号脱敏。"""
    params: list[object] = []
    where = ""
    if keyword:
        pattern = f"%{escape_like(keyword)}%"
        where = """WHERE (c.name LIKE %s OR a.username LIKE %s
                      OR sc.student_no LIKE %s OR st.staff_no LIKE %s)"""
        params = [pattern, pattern, pattern, pattern]

    def work(conn) -> dict:
        rows = conn.execute(
            _CUSTOMER_SELECT + where + " ORDER BY c.customer_id", tuple(params)
        ).fetchall()
        return {"items": [_customer_row(row) for row in rows], "count": len(rows)}

    return db.run(DB_ROLE_STAFF, work)


def create_customer(
    db: Database,
    *,
    username: str,
    password: str,
    name: str,
    phone: str,
    customer_type: str,
    student_no: str | None = None,
    major: str | None = None,
    staff_no: str | None = None,
    department: str | None = None,
) -> dict:
    """创建校园用户：账号、customer 与匹配子类在同一事务中写入，任一步失败整体回滚。"""
    password_hash = hash_password(password)

    def work(conn) -> dict:
        account_result = conn.execute(
            """INSERT INTO account (
                   username, password_hash, pwd_algo, role, is_active, password_changed_at
               ) VALUES (%s, %s, %s, %s, 1, CURRENT_TIMESTAMP(6))""",
            (username, password_hash, PASSWORD_ALGO, AccountRole.CUSTOMER.value),
        )
        account_id = account_result.lastrowid
        customer_result = conn.execute(
            """INSERT INTO customer (account_id, name, phone, customer_type)
               VALUES (%s, %s, %s, %s)""",
            (account_id, name, phone, customer_type),
        )
        customer_id = customer_result.lastrowid
        if customer_type == CustomerType.STUDENT.value:
            conn.execute(
                "INSERT INTO student_customer (customer_id, student_no, major) VALUES (%s, %s, %s)",
                (customer_id, student_no, major),
            )
        else:
            conn.execute(
                "INSERT INTO staff_customer (customer_id, staff_no, department) VALUES (%s, %s, %s)",
                (customer_id, staff_no, department),
            )
        return {
            "account_id": account_id,
            "customer_id": customer_id,
            "username": username,
            "name": name,
            "masked_phone": _mask(phone),
            "customer_type": customer_type,
            "student_no": student_no,
            "major": major if customer_type == CustomerType.STUDENT.value else None,
            "staff_no": staff_no,
            "department": department if customer_type == CustomerType.STAFF_MEMBER.value else None,
        }

    return db.run(DB_ROLE_ADMIN, work)


def update_customer(db: Database, *, customer_id: int, fields: dict) -> dict:
    """修改用户姓名或手机号；fields 仅包含请求中出现的字段。"""
    assignments: list[str] = []
    params: list[object] = []
    if "name" in fields:
        assignments.append("name = %s")
        params.append(fields["name"])
    if "phone" in fields:
        assignments.append("phone = %s")
        params.append(fields["phone"])
    if not assignments:
        raise ApiError(422, "没有可更新的字段")
    params.append(customer_id)
    query = f"UPDATE customer SET {', '.join(assignments)} WHERE customer_id = %s"

    def work(conn) -> dict:
        conn.execute(query, tuple(params))
        row = conn.execute(
            """SELECT customer_id, account_id, name, phone, customer_type
               FROM customer WHERE customer_id = %s""",
            (customer_id,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "用户不存在")
        return {
            "customer_id": row["customer_id"],
            "account_id": row["account_id"],
            "name": row["name"],
            "masked_phone": _mask(row["phone"]),
            "customer_type": row["customer_type"],
        }

    return db.run(DB_ROLE_ADMIN, work)


def list_employees(db: Database) -> dict:
    """查询员工及其账号角色与状态，手机号脱敏。"""
    def work(conn) -> dict:
        rows = conn.execute(
            """SELECT e.employee_id, e.account_id, a.username, a.role, a.is_active,
                      e.employee_no, e.name,
                      CONCAT(LEFT(e.phone, 3), '****', RIGHT(e.phone, 4)) AS masked_phone
               FROM employee AS e
               JOIN account AS a ON a.account_id = e.account_id
               ORDER BY e.employee_id"""
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["is_active"] = flag(item["is_active"])
            items.append(item)
        return {"items": items, "count": len(items)}

    return db.run(DB_ROLE_STAFF, work)


def create_employee(
    db: Database,
    *,
    username: str,
    password: str,
    role: str,
    employee_no: str,
    name: str,
    phone: str | None = None,
) -> dict:
    """创建员工：账号（STAFF/ADMIN）与 employee 记录在同一事务写入。"""
    if role not in (AccountRole.STAFF.value, AccountRole.ADMIN.value):
        raise ApiError(422, "员工角色仅支持 STAFF 或 ADMIN")
    password_hash = hash_password(password)

    def work(conn) -> dict:
        account_result = conn.execute(
            """INSERT INTO account (
                   username, password_hash, pwd_algo, role, is_active, password_changed_at
               ) VALUES (%s, %s, %s, %s, 1, CURRENT_TIMESTAMP(6))""",
            (username, password_hash, PASSWORD_ALGO, role),
        )
        account_id = account_result.lastrowid
        employee_result = conn.execute(
            """INSERT INTO employee (account_id, employee_no, name, phone)
               VALUES (%s, %s, %s, %s)""",
            (account_id, employee_no, name, phone),
        )
        employee_id = employee_result.lastrowid
        return {
            "account_id": account_id,
            "employee_id": employee_id,
            "username": username,
            "role": role,
            "employee_no": employee_no,
            "name": name,
            "masked_phone": _mask(phone),
        }

    return db.run(DB_ROLE_ADMIN, work)


def set_account_active(
    db: Database, *, account_id: int, is_active: bool, actor_account_id: int
) -> dict:
    """启用或停用账号；不能停用当前登录账号；停用或锁定立即影响会话校验。"""
    if account_id == actor_account_id and not is_active:
        raise ApiError(422, "不能停用当前登录的账号")

    def work(conn) -> dict:
        account = conn.execute(
            "SELECT account_id, is_active FROM account WHERE account_id = %s FOR UPDATE",
            (account_id,),
        ).fetchone()
        if account is None:
            raise ApiError(404, "账号不存在")
        conn.execute(
            "UPDATE account SET is_active = %s WHERE account_id = %s",
            (1 if is_active else 0, account_id),
        )
        return {"account_id": account_id, "is_active": bool(is_active)}

    return db.run(DB_ROLE_ADMIN, work)


def list_companies(db: Database) -> dict:
    """快递公司列表。"""
    def work(conn) -> dict:
        rows = conn.execute(
            "SELECT company_id, company_name, contact_phone FROM courier_company ORDER BY company_id"
        ).fetchall()
        return {"items": [dict(row) for row in rows], "count": len(rows)}

    return db.run(DB_ROLE_STAFF, work)


def create_company(db: Database, *, company_name: str, contact_phone: str | None) -> dict:
    """新增快递公司。"""
    def work(conn) -> dict:
        result = conn.execute(
            "INSERT INTO courier_company (company_name, contact_phone) VALUES (%s, %s)",
            (company_name, contact_phone),
        )
        row = conn.execute(
            "SELECT company_id, company_name, contact_phone FROM courier_company WHERE company_id = %s",
            (result.lastrowid,),
        ).fetchone()
        return dict(row)

    return db.run(DB_ROLE_ADMIN, work)


def update_company(
    db: Database, *, company_id: int, company_name: str, contact_phone: str | None
) -> dict:
    """修改快递公司名称与联系电话。"""
    def work(conn) -> dict:
        conn.execute(
            """UPDATE courier_company SET company_name = %s, contact_phone = %s
               WHERE company_id = %s""",
            (company_name, contact_phone, company_id),
        )
        row = conn.execute(
            """SELECT company_id, company_name, contact_phone
               FROM courier_company WHERE company_id = %s""",
            (company_id,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "快递公司不存在")
        return dict(row)

    return db.run(DB_ROLE_ADMIN, work)


def delete_company(db: Database, *, company_id: int) -> dict:
    """删除未被引用的快递公司；已被包裹引用时返回 409。"""
    def work(conn) -> dict:
        result = conn.execute(
            "DELETE FROM courier_company WHERE company_id = %s", (company_id,)
        )
        if result.rowcount == 0:
            raise ApiError(404, "快递公司不存在")
        return {"company_id": company_id, "deleted": True}

    return db.run(DB_ROLE_ADMIN, work)


def list_areas(db: Database) -> dict:
    """货位区域列表。"""
    def work(conn) -> dict:
        rows = conn.execute(
            "SELECT area_id, area_name, location_description FROM storage_area ORDER BY area_id"
        ).fetchall()
        return {"items": [dict(row) for row in rows], "count": len(rows)}

    return db.run(DB_ROLE_STAFF, work)


def create_area(
    db: Database, *, area_name: str, location_description: str | None
) -> dict:
    """新增货位区域。"""
    def work(conn) -> dict:
        result = conn.execute(
            "INSERT INTO storage_area (area_name, location_description) VALUES (%s, %s)",
            (area_name, location_description),
        )
        row = conn.execute(
            """SELECT area_id, area_name, location_description
               FROM storage_area WHERE area_id = %s""",
            (result.lastrowid,),
        ).fetchone()
        return dict(row)

    return db.run(DB_ROLE_ADMIN, work)


def list_slots(db: Database, *, area_id: int | None = None) -> dict:
    """货位列表（含启用与占用状态）。"""
    def work(conn) -> dict:
        rows = conn.execute(
            """SELECT s.area_id, a.area_name, s.slot_no, s.is_enabled,
                      EXISTS (
                          SELECT 1 FROM parcel AS p
                          WHERE p.area_id = s.area_id AND p.slot_no = s.slot_no
                            AND p.status = 'WAITING'
                      ) AS is_occupied
               FROM storage_slot AS s
               JOIN storage_area AS a ON a.area_id = s.area_id
               WHERE (%s IS NULL OR s.area_id = %s)
               ORDER BY s.area_id, s.slot_no""",
            (area_id, area_id),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["is_enabled"] = flag(item["is_enabled"])
            item["is_occupied"] = flag(item["is_occupied"])
            items.append(item)
        return {"items": items, "count": len(items)}

    return db.run(DB_ROLE_STAFF, work)


def create_slot(db: Database, *, area_id: int, slot_no: str) -> dict:
    """新增货位；区域不存在或编号重复时拒绝。"""
    def work(conn) -> dict:
        area = conn.execute(
            "SELECT area_id FROM storage_area WHERE area_id = %s", (area_id,)
        ).fetchone()
        if area is None:
            raise ApiError(422, "所属区域不存在")
        conn.execute(
            "INSERT INTO storage_slot (area_id, slot_no, is_enabled) VALUES (%s, %s, 1)",
            (area_id, slot_no),
        )
        return {"area_id": area_id, "slot_no": slot_no, "is_enabled": True, "is_occupied": False}

    return db.run(DB_ROLE_ADMIN, work)


def set_slot_enabled(db: Database, *, area_id: int, slot_no: str, is_enabled: bool) -> dict:
    """启用/停用货位；存在待取包裹的货位不能停用。"""
    def work(conn) -> dict:
        slot = conn.execute(
            """SELECT is_enabled FROM storage_slot
               WHERE area_id = %s AND slot_no = %s FOR UPDATE""",
            (area_id, slot_no),
        ).fetchone()
        if slot is None:
            raise ApiError(404, "货位不存在")
        if flag(slot["is_enabled"]) == is_enabled:
            return {"area_id": area_id, "slot_no": slot_no, "is_enabled": bool(is_enabled)}
        if not is_enabled:
            occupied = conn.execute(
                """SELECT 1 AS occupied FROM parcel
                   WHERE area_id = %s AND slot_no = %s AND status = %s LIMIT 1""",
                (area_id, slot_no, ParcelStatus.WAITING.value),
            ).fetchone()
            if occupied is not None:
                raise ApiError(409, "货位当前有待取包裹，不能停用")
        conn.execute(
            "UPDATE storage_slot SET is_enabled = %s WHERE area_id = %s AND slot_no = %s",
            (1 if is_enabled else 0, area_id, slot_no),
        )
        return {"area_id": area_id, "slot_no": slot_no, "is_enabled": bool(is_enabled)}

    return db.run(DB_ROLE_ADMIN, work)


def reference_options(db: Database) -> dict:
    """入库/检索表单所需的下拉数据：快递公司、用户、区域与货位占用状态。"""
    def work(conn) -> dict:
        companies = conn.execute(
            "SELECT company_id, company_name FROM courier_company ORDER BY company_id"
        ).fetchall()
        customers = conn.execute(
            """SELECT customer_id, name, customer_type,
                      CONCAT(LEFT(phone, 3), '****', RIGHT(phone, 4)) AS masked_phone
               FROM customer ORDER BY customer_id"""
        ).fetchall()
        areas = conn.execute(
            "SELECT area_id, area_name FROM storage_area ORDER BY area_id"
        ).fetchall()
        slots = conn.execute(
            """SELECT s.area_id, s.slot_no, s.is_enabled,
                      EXISTS (
                          SELECT 1 FROM parcel AS p
                          WHERE p.area_id = s.area_id AND p.slot_no = s.slot_no
                            AND p.status = 'WAITING'
                      ) AS is_occupied
               FROM storage_slot AS s
               ORDER BY s.area_id, s.slot_no"""
        ).fetchall()
        slot_items = []
        for row in slots:
            item = dict(row)
            item["is_enabled"] = flag(item["is_enabled"])
            item["is_occupied"] = flag(item["is_occupied"])
            slot_items.append(item)
        return {
            "companies": companies,
            "customers": customers,
            "areas": areas,
            "slots": slot_items,
            "overdue_days": OVERDUE_DAYS,
        }

    return db.run(DB_ROLE_STAFF, work)

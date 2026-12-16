"""包裹业务：入库分配货位、多条件检索、取件码核验与取件、退回。"""

from __future__ import annotations

import math
from datetime import timedelta

import pymysql

from ..config import Settings
from ..constants import (
    DB_ROLE_STAFF,
    OVERDUE_DAYS,
    PICKUP_CODE_RETRY,
    PICKUP_LOCK_MINUTES,
    PICKUP_MAX_FAILURES,
    AuditAction,
    AuditResult,
    EventType,
    ParcelStatus,
    TargetType,
)
from ..db.connection import Database
from ..db.errors import ApiError, is_pickup_code_collision
from .audit_service import insert_audit
from .crypto import encrypt_pickup_code, generate_pickup_code, pickup_code_hash, verify_pickup_code
from .serialize import flag, iso
from .validation import escape_like

_SUMMARY_SQL = """
    SELECT p.parcel_id, p.company_id, cc.company_name, p.tracking_no,
           p.customer_id, c.name AS customer_name,
           CONCAT(LEFT(c.phone, 3), '****', RIGHT(c.phone, 4)) AS masked_phone,
           p.area_id, sa.area_name, p.slot_no, p.status, p.arrived_at,
           pr.picked_up_at,
           EXISTS (
               SELECT 1 FROM exception_record AS e
               WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN'
           ) AS has_open_exception,
           (p.status = 'WAITING'
            AND p.arrived_at < DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL %s DAY)) AS is_overdue
    FROM parcel AS p
    JOIN courier_company AS cc ON cc.company_id = p.company_id
    JOIN customer AS c ON c.customer_id = p.customer_id
    JOIN storage_area AS sa ON sa.area_id = p.area_id
    LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
"""


def _summary(row: dict) -> dict:
    return {
        "parcel_id": row["parcel_id"],
        "company_id": row["company_id"],
        "company_name": row["company_name"],
        "tracking_no": row["tracking_no"],
        "customer_id": row["customer_id"],
        "customer_name": row["customer_name"],
        "masked_phone": row["masked_phone"],
        "area_id": row["area_id"],
        "area_name": row["area_name"],
        "slot_no": row["slot_no"],
        "status": row["status"],
        "arrived_at": iso(row["arrived_at"]),
        "picked_up_at": iso(row["picked_up_at"]),
        "has_open_exception": flag(row["has_open_exception"]),
        "is_overdue": flag(row["is_overdue"]),
    }


def list_parcels(
    db: Database,
    *,
    company_id: int | None = None,
    tracking_no: str | None = None,
    customer: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> dict:
    """多条件检索包裹；所有筛选值走绑定参数，LIKE 通配符已转义。"""
    conditions: list[str] = ["1 = 1"]
    params: list[object] = [OVERDUE_DAYS]
    if company_id is not None:
        conditions.append("p.company_id = %s")
        params.append(company_id)
    if tracking_no:
        conditions.append("p.tracking_no LIKE %s")
        params.append(f"%{escape_like(tracking_no)}%")
    if customer:
        if customer.isdigit():
            conditions.append("(p.customer_id = %s OR c.name LIKE %s)")
            params.extend([int(customer), f"%{escape_like(customer)}%"])
        else:
            conditions.append("c.name LIKE %s")
            params.append(f"%{escape_like(customer)}%")
    if status:
        conditions.append("p.status = %s")
        params.append(status)
    params.append(limit)
    # 仅拼接固定的条件片段，用户输入全部通过 %s 绑定。
    query = (
        _SUMMARY_SQL
        + " WHERE "
        + " AND ".join(conditions)
        + " ORDER BY p.arrived_at DESC, p.parcel_id DESC LIMIT %s"
    )

    def work(conn) -> dict:
        rows = conn.execute(query, tuple(params)).fetchall()
        return {"items": [_summary(row) for row in rows], "count": len(rows)}

    return db.run(DB_ROLE_STAFF, work)


def get_parcel_detail(db: Database, parcel_id: int) -> dict:
    """工作人员视角的包裹详情：基础信息、取件记录、异常与事件时间线。"""
    def work(conn) -> dict:
        row = conn.execute(
            """SELECT p.parcel_id, p.company_id, cc.company_name, p.tracking_no,
                      p.customer_id, c.name AS customer_name, c.customer_type,
                      CONCAT(LEFT(c.phone, 3), '****', RIGHT(c.phone, 4)) AS masked_phone,
                      p.area_id, sa.area_name, p.slot_no, p.status, p.arrived_at,
                      pr.picked_up_at,
                      p.received_by, e_in.name AS received_by_name,
                      EXISTS (
                          SELECT 1 FROM exception_record AS e
                          WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN'
                      ) AS has_open_exception,
                      (p.status = 'WAITING'
                       AND p.arrived_at < DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL %s DAY)) AS is_overdue
               FROM parcel AS p
               JOIN courier_company AS cc ON cc.company_id = p.company_id
               JOIN customer AS c ON c.customer_id = p.customer_id
               JOIN storage_area AS sa ON sa.area_id = p.area_id
               JOIN employee AS e_in ON e_in.employee_id = p.received_by
               LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
               WHERE p.parcel_id = %s""",
            (OVERDUE_DAYS, parcel_id),
        ).fetchone()
        if row is None:
            raise ApiError(404, "包裹不存在")
        detail = _summary(row)
        detail["customer_type"] = row["customer_type"]
        detail["received_by"] = row["received_by"]
        detail["received_by_name"] = row["received_by_name"]

        pickup = conn.execute(
            """SELECT pr.pickup_id, pr.handled_by, e.name AS handled_by_name, pr.picked_up_at
               FROM pickup_record AS pr
               JOIN employee AS e ON e.employee_id = pr.handled_by
               WHERE pr.parcel_id = %s""",
            (parcel_id,),
        ).fetchone()
        detail["pickup_record"] = (
            {
                "pickup_id": pickup["pickup_id"],
                "handled_by": pickup["handled_by"],
                "handled_by_name": pickup["handled_by_name"],
                "picked_up_at": iso(pickup["picked_up_at"]),
            }
            if pickup
            else None
        )

        exceptions = conn.execute(
            """SELECT x.exception_id, x.exception_type, x.description, x.status,
                      x.reported_by, er.name AS reported_by_name, x.reported_at,
                      x.resolved_by, es.name AS resolved_by_name, x.resolved_at, x.resolution
               FROM exception_record AS x
               JOIN employee AS er ON er.employee_id = x.reported_by
               LEFT JOIN employee AS es ON es.employee_id = x.resolved_by
               WHERE x.parcel_id = %s
               ORDER BY x.exception_id DESC""",
            (parcel_id,),
        ).fetchall()
        detail["exceptions"] = [
            {
                "exception_id": item["exception_id"],
                "exception_type": item["exception_type"],
                "description": item["description"],
                "status": item["status"],
                "reported_by": item["reported_by"],
                "reported_by_name": item["reported_by_name"],
                "reported_at": iso(item["reported_at"]),
                "resolved_by": item["resolved_by"],
                "resolved_by_name": item["resolved_by_name"],
                "resolved_at": iso(item["resolved_at"]),
                "resolution": item["resolution"],
            }
            for item in exceptions
        ]

        events = conn.execute(
            """SELECT ev.event_id, ev.event_type, ev.before_status, ev.after_status,
                      ev.operated_by, e.name AS operated_by_name, ev.occurred_at, ev.remark
               FROM parcel_event AS ev
               JOIN employee AS e ON e.employee_id = ev.operated_by
               WHERE ev.parcel_id = %s
               ORDER BY ev.event_id ASC""",
            (parcel_id,),
        ).fetchall()
        detail["events"] = [
            {
                "event_id": item["event_id"],
                "event_type": item["event_type"],
                "before_status": item["before_status"],
                "after_status": item["after_status"],
                "operated_by": item["operated_by"],
                "operated_by_name": item["operated_by_name"],
                "occurred_at": iso(item["occurred_at"]),
                "remark": item["remark"],
            }
            for item in events
        ]
        return detail

    return db.run(DB_ROLE_STAFF, work)


def inbound_parcel(
    db: Database,
    settings: Settings,
    *,
    company_id: int,
    tracking_no: str,
    customer_id: int,
    area_id: int,
    slot_no: str,
    employee_id: int,
) -> dict:
    """入库登记：生成取件码密文并 CALL sp_register_inbound 原子写入；取件码仅本次明文返回。"""
    def work(conn) -> dict:
        company = conn.execute(
            "SELECT company_id FROM courier_company WHERE company_id = %s", (company_id,)
        ).fetchone()
        if company is None:
            raise ApiError(422, "快递公司不存在")
        customer = conn.execute(
            "SELECT customer_id FROM customer WHERE customer_id = %s", (customer_id,)
        ).fetchone()
        if customer is None:
            raise ApiError(422, "收件人不存在")
        area = conn.execute(
            "SELECT area_id FROM storage_area WHERE area_id = %s", (area_id,)
        ).fetchone()
        if area is None:
            raise ApiError(422, "货位区域不存在")
        slot = conn.execute(
            "SELECT is_enabled FROM storage_slot WHERE area_id = %s AND slot_no = %s",
            (area_id, slot_no),
        ).fetchone()
        if slot is None:
            raise ApiError(404, "货位不存在")
        if not flag(slot["is_enabled"]):
            raise ApiError(409, "货位已停用，无法入库")

        parcel_id: int | None = None
        code = ""
        for attempt in range(PICKUP_CODE_RETRY):
            code = generate_pickup_code()
            code_hash = pickup_code_hash(code, settings.hmac_key)
            code_enc = encrypt_pickup_code(code, settings.aes_key)
            conn.execute("SAVEPOINT pickup_code_try")
            try:
                conn.execute("SET @new_parcel_id = NULL")
                conn.execute(
                    """CALL sp_register_inbound(%s, %s, %s, %s, %s, %s, %s, %s, @new_parcel_id)""",
                    (
                        company_id,
                        tracking_no,
                        customer_id,
                        area_id,
                        slot_no,
                        code_hash,
                        code_enc,
                        employee_id,
                    ),
                )
                conn.drain()
                parcel_id = conn.execute(
                    "SELECT @new_parcel_id AS parcel_id"
                ).fetchone()["parcel_id"]
                conn.execute("RELEASE SAVEPOINT pickup_code_try")
                break
            except pymysql.MySQLError as exc:
                if is_pickup_code_collision(exc) and attempt < PICKUP_CODE_RETRY - 1:
                    conn.execute("ROLLBACK TO SAVEPOINT pickup_code_try")
                    continue
                raise
        if parcel_id is None:
            raise ApiError(409, "取件码生成冲突，请重试")

        row = conn.execute(
            """SELECT p.parcel_id, p.company_id, cc.company_name, p.tracking_no,
                      p.customer_id, c.name AS customer_name,
                      p.area_id, sa.area_name, p.slot_no, p.status, p.arrived_at
               FROM parcel AS p
               JOIN courier_company AS cc ON cc.company_id = p.company_id
               JOIN customer AS c ON c.customer_id = p.customer_id
               JOIN storage_area AS sa ON sa.area_id = p.area_id
               WHERE p.parcel_id = %s""",
            (parcel_id,),
        ).fetchone()
        return {
            "parcel_id": row["parcel_id"],
            "company_id": row["company_id"],
            "company_name": row["company_name"],
            "tracking_no": row["tracking_no"],
            "customer_id": row["customer_id"],
            "customer_name": row["customer_name"],
            "area_id": row["area_id"],
            "area_name": row["area_name"],
            "slot_no": row["slot_no"],
            "status": row["status"],
            "arrived_at": iso(row["arrived_at"]),
            "pickup_code": code,
        }

    return db.run(DB_ROLE_STAFF, work)


def verify_and_complete_pickup(
    db: Database,
    settings: Settings,
    *,
    parcel_id: int,
    pickup_code: str,
    employee_id: int,
    account_id: int,
    ip: str | None,
) -> dict:
    """取件码核验：先锁包裹，再检查状态/异常/核验锁定，最后恒定时间比对 HMAC。

    sp_complete_pickup 不校验输入取件码：后端在同一事务内先 SELECT ... FOR UPDATE、
    核验 HMAC 与失败锁定，成功后 CALL 存储过程并统一提交。
    连续失败计数独立于登录失败：以同一包裹的 PICKUP_VERIFY_FAIL/FAILED 审计日志为准，
    连续 5 次失败后锁定 10 分钟（从第 5 次失败时间起算），锁定期内请求直接 423 且不追加日志。
    """
    def work(conn) -> dict:
        parcel = conn.execute(
            """SELECT parcel_id, status, pickup_code_hash
               FROM parcel WHERE parcel_id = %s FOR UPDATE""",
            (parcel_id,),
        ).fetchone()
        if parcel is None:
            raise ApiError(404, "包裹不存在")
        if parcel["status"] != ParcelStatus.WAITING:
            raise ApiError(409, "包裹当前状态不可办理取件")
        open_exception = conn.execute(
            """SELECT exception_id FROM exception_record
               WHERE parcel_id = %s AND status = 'OPEN' LIMIT 1""",
            (parcel_id,),
        ).fetchone()
        if open_exception is not None:
            raise ApiError(409, "该包裹存在未解决异常，暂不能取件")

        failures = conn.execute(
            """SELECT occurred_at FROM security_audit_log
               WHERE action = %s AND result = %s AND target_type = %s AND target_id = %s
               ORDER BY log_id ASC""",
            (
                AuditAction.PICKUP_VERIFY_FAIL.value,
                AuditResult.FAILED.value,
                TargetType.PARCEL.value,
                parcel_id,
            ),
        ).fetchall()
        now = conn.execute("SELECT CURRENT_TIMESTAMP(6) AS now").fetchone()["now"]
        streak = 0
        locked_until = None
        for item in failures:
            occurred = item["occurred_at"]
            if locked_until is not None:
                if occurred < locked_until:
                    continue
                streak = 0
                locked_until = None
            streak += 1
            if streak >= PICKUP_MAX_FAILURES:
                locked_until = occurred + timedelta(minutes=PICKUP_LOCK_MINUTES)
        if locked_until is not None:
            if now < locked_until:
                minutes = max(1, math.ceil((locked_until - now).total_seconds() / 60))
                raise ApiError(
                    423,
                    f"该包裹取件核验已锁定，请约 {minutes} 分钟后再试",
                    data={
                        "remaining_attempts": 0,
                        "locked_until": iso(locked_until),
                        "retry_after_minutes": minutes,
                    },
                )
            streak = 0

        code = pickup_code.strip()
        if not verify_pickup_code(code, parcel["pickup_code_hash"], settings.hmac_key):
            new_streak = streak + 1
            insert_audit(
                conn,
                actor_account_id=account_id,
                action=AuditAction.PICKUP_VERIFY_FAIL.value,
                target_type=TargetType.PARCEL.value,
                target_id=parcel_id,
                result=AuditResult.FAILED.value,
                ip=ip,
                detail=f"取件码核验失败（连续第 {new_streak} 次）",
            )
            if new_streak >= PICKUP_MAX_FAILURES:
                raise ApiError(
                    422,
                    f"取件码不正确，连续失败 {PICKUP_MAX_FAILURES} 次，"
                    f"该包裹取件核验已锁定 {PICKUP_LOCK_MINUTES} 分钟",
                    data={"remaining_attempts": 0, "locked_minutes": PICKUP_LOCK_MINUTES},
                    commit=True,
                )
            remaining = PICKUP_MAX_FAILURES - new_streak
            raise ApiError(
                422,
                f"取件码不正确，还可尝试 {remaining} 次",
                data={"remaining_attempts": remaining},
                commit=True,
            )

        conn.execute(
            "CALL sp_complete_pickup(%s, %s)", (parcel_id, employee_id)
        )
        conn.drain()
        record = conn.execute(
            """SELECT pickup_id, picked_up_at FROM pickup_record
               WHERE parcel_id = %s""",
            (parcel_id,),
        ).fetchone()
        return {
            "parcel_id": parcel_id,
            "pickup_id": record["pickup_id"],
            "status": ParcelStatus.PICKED_UP.value,
            "picked_up_at": iso(record["picked_up_at"]),
            "slot_released": True,
        }

    return db.run(DB_ROLE_STAFF, work)


def return_parcel(
    db: Database,
    *,
    parcel_id: int,
    reason: str,
    employee_id: int,
    account_id: int,
    ip: str | None,
) -> dict:
    """退回待取包裹：状态改为 RETURNED、写事件与审计，货位随 WAITING 结束自动释放。"""
    def work(conn) -> dict:
        parcel = conn.execute(
            "SELECT status FROM parcel WHERE parcel_id = %s FOR UPDATE", (parcel_id,)
        ).fetchone()
        if parcel is None:
            raise ApiError(404, "包裹不存在")
        if parcel["status"] != ParcelStatus.WAITING:
            raise ApiError(409, "仅待取件状态的包裹可以办理退回")
        conn.execute(
            "UPDATE parcel SET status = %s WHERE parcel_id = %s",
            (ParcelStatus.RETURNED.value, parcel_id),
        )
        conn.execute(
            """INSERT INTO parcel_event (
                   parcel_id, event_type, before_status, after_status, operated_by, remark
               ) VALUES (%s, %s, %s, %s, %s, %s)""",
            (
                parcel_id,
                EventType.RETURN.value,
                ParcelStatus.WAITING.value,
                ParcelStatus.RETURNED.value,
                employee_id,
                reason,
            ),
        )
        insert_audit(
            conn,
            actor_account_id=account_id,
            action=AuditAction.RETURN.value,
            target_type=TargetType.PARCEL.value,
            target_id=parcel_id,
            result=AuditResult.SUCCESS.value,
            ip=ip,
            detail=f"退回原因：{reason}",
        )
        return {
            "parcel_id": parcel_id,
            "status": ParcelStatus.RETURNED.value,
            "slot_released": True,
        }

    return db.run(DB_ROLE_STAFF, work)

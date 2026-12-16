"""异常登记与解决：OPEN 阻断取件，RESOLVED 后恢复；一律先锁包裹再写记录。"""

from __future__ import annotations

from ..constants import (
    DB_ROLE_STAFF,
    AuditAction,
    AuditResult,
    EventType,
    ExceptionStatus,
    ParcelStatus,
    TargetType,
)
from ..db.connection import Database
from ..db.errors import ApiError
from .audit_service import insert_audit
from .serialize import iso


def list_exceptions(
    db: Database,
    *,
    status: str | None = None,
    parcel_id: int | None = None,
    limit: int = 100,
) -> dict:
    """按状态与包裹筛选异常记录，包含登记人/处理人姓名。"""
    def work(conn) -> dict:
        rows = conn.execute(
            """SELECT x.exception_id, x.parcel_id, p.tracking_no, p.status AS parcel_status,
                      c.name AS customer_name, cc.company_name,
                      x.exception_type, x.description, x.status,
                      x.reported_by, er.name AS reported_by_name, x.reported_at,
                      x.resolved_by, es.name AS resolved_by_name, x.resolved_at, x.resolution
               FROM exception_record AS x
               JOIN parcel AS p ON p.parcel_id = x.parcel_id
               JOIN customer AS c ON c.customer_id = p.customer_id
               JOIN courier_company AS cc ON cc.company_id = p.company_id
               JOIN employee AS er ON er.employee_id = x.reported_by
               LEFT JOIN employee AS es ON es.employee_id = x.resolved_by
               WHERE (%s IS NULL OR x.status = %s)
                 AND (%s IS NULL OR x.parcel_id = %s)
               ORDER BY x.reported_at DESC, x.exception_id DESC
               LIMIT %s""",
            (status, status, parcel_id, parcel_id, limit),
        ).fetchall()
        return {
            "items": [
                {
                    "exception_id": row["exception_id"],
                    "parcel_id": row["parcel_id"],
                    "tracking_no": row["tracking_no"],
                    "parcel_status": row["parcel_status"],
                    "customer_name": row["customer_name"],
                    "company_name": row["company_name"],
                    "exception_type": row["exception_type"],
                    "description": row["description"],
                    "status": row["status"],
                    "reported_by": row["reported_by"],
                    "reported_by_name": row["reported_by_name"],
                    "reported_at": iso(row["reported_at"]),
                    "resolved_by": row["resolved_by"],
                    "resolved_by_name": row["resolved_by_name"],
                    "resolved_at": iso(row["resolved_at"]),
                    "resolution": row["resolution"],
                }
                for row in rows
            ],
            "count": len(rows),
        }

    return db.run(DB_ROLE_STAFF, work)


def open_exception(
    db: Database,
    *,
    parcel_id: int,
    exception_type: str,
    description: str,
    employee_id: int,
) -> dict:
    """登记异常：仅待取件包裹可登记，同一包裹最多一条 OPEN 异常；写 EXCEPTION_OPEN 事件。"""
    def work(conn) -> dict:
        parcel = conn.execute(
            "SELECT status FROM parcel WHERE parcel_id = %s FOR UPDATE", (parcel_id,)
        ).fetchone()
        if parcel is None:
            raise ApiError(404, "包裹不存在")
        if parcel["status"] != ParcelStatus.WAITING:
            raise ApiError(409, "仅待取件状态的包裹可以登记异常")
        existing = conn.execute(
            "SELECT exception_id FROM exception_record WHERE parcel_id = %s AND status = %s",
            (parcel_id, ExceptionStatus.OPEN.value),
        ).fetchone()
        if existing is not None:
            raise ApiError(409, "该包裹已有未解决的异常")
        result = conn.execute(
            """INSERT INTO exception_record (
                   parcel_id, exception_type, description, status, reported_by, reported_at
               ) VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP(6))""",
            (
                parcel_id,
                exception_type,
                description,
                ExceptionStatus.OPEN.value,
                employee_id,
            ),
        )
        exception_id = result.lastrowid
        row = conn.execute(
            "SELECT reported_at FROM exception_record WHERE exception_id = %s",
            (exception_id,),
        ).fetchone()
        conn.execute(
            """INSERT INTO parcel_event (
                   parcel_id, event_type, before_status, after_status, operated_by, remark
               ) VALUES (%s, %s, %s, %s, %s, %s)""",
            (
                parcel_id,
                EventType.EXCEPTION_OPEN.value,
                ParcelStatus.WAITING.value,
                ParcelStatus.WAITING.value,
                employee_id,
                description,
            ),
        )
        return {
            "exception_id": exception_id,
            "parcel_id": parcel_id,
            "exception_type": exception_type,
            "description": description,
            "status": ExceptionStatus.OPEN.value,
            "reported_at": iso(row["reported_at"]),
        }

    return db.run(DB_ROLE_STAFF, work)


def resolve_exception(
    db: Database,
    *,
    exception_id: int,
    resolution: str,
    employee_id: int,
    account_id: int,
    ip: str | None,
) -> dict:
    """解决异常：写处理人/时间/说明与 EXCEPTION_RESOLVE 事件及审计，重复处理返回 409。"""
    def work(conn) -> dict:
        found = conn.execute(
            "SELECT parcel_id FROM exception_record WHERE exception_id = %s",
            (exception_id,),
        ).fetchone()
        if found is None:
            raise ApiError(404, "异常记录不存在")
        # 与取件/退回保持相同的加锁顺序：先包裹后异常，避免死锁。
        parcel = conn.execute(
            "SELECT status FROM parcel WHERE parcel_id = %s FOR UPDATE",
            (found["parcel_id"],),
        ).fetchone()
        record = conn.execute(
            """SELECT exception_id, parcel_id, status FROM exception_record
               WHERE exception_id = %s FOR UPDATE""",
            (exception_id,),
        ).fetchone()
        if record["status"] != ExceptionStatus.OPEN:
            raise ApiError(409, "该异常已解决，不能重复处理")
        conn.execute(
            """UPDATE exception_record
               SET status = %s, resolved_by = %s, resolved_at = CURRENT_TIMESTAMP(6), resolution = %s
               WHERE exception_id = %s""",
            (
                ExceptionStatus.RESOLVED.value,
                employee_id,
                resolution,
                exception_id,
            ),
        )
        conn.execute(
            """INSERT INTO parcel_event (
                   parcel_id, event_type, before_status, after_status, operated_by, remark
               ) VALUES (%s, %s, %s, %s, %s, %s)""",
            (
                record["parcel_id"],
                EventType.EXCEPTION_RESOLVE.value,
                parcel["status"],
                parcel["status"],
                employee_id,
                resolution,
            ),
        )
        insert_audit(
            conn,
            actor_account_id=account_id,
            action=AuditAction.EXCEPTION_RESOLVE.value,
            target_type=TargetType.PARCEL.value,
            target_id=record["parcel_id"],
            result=AuditResult.SUCCESS.value,
            ip=ip,
            detail=f"exception_id={exception_id}；{resolution}",
        )
        return {
            "exception_id": exception_id,
            "parcel_id": record["parcel_id"],
            "status": ExceptionStatus.RESOLVED.value,
        }

    return db.run(DB_ROLE_STAFF, work)

"""客户本人包裹查询：以 app_customer 只读脱敏视图（@current_customer_id 归属过滤）读取，
再由 app_staff 角色补充运单号、取件码密文与取件时间；越权访问写审计并返回 403。"""

from __future__ import annotations

from ..config import Settings
from ..constants import DB_ROLE_CUSTOMER, DB_ROLE_STAFF, AuditAction, AuditResult, ParcelStatus, TargetType
from ..db.connection import Database
from ..db.errors import ApiError
from .audit_service import insert_audit
from .crypto import decrypt_pickup_code
from .serialize import flag, iso


def _view_row(row: dict) -> dict:
    return {
        "parcel_id": row["parcel_id"],
        "company_name": row["company_name"],
        "customer_name": row["customer_name"],
        "masked_phone": row["masked_phone"],
        "status": row["status"],
        "arrived_at": iso(row["arrived_at"]),
        "area_id": row["area_id"],
        "slot_no": row["slot_no"],
    }


def list_my_parcels(
    db: Database,
    settings: Settings,
    *,
    customer_id: int,
    status: str | None = None,
) -> dict:
    """本人全部包裹；待取状态附带解密后的取件码，历史包裹为 None。"""
    def own(conn) -> list[dict]:
        return conn.execute(
            """SELECT v.parcel_id, v.company_name, v.customer_name,
                      v.masked_phone, v.status, v.arrived_at, v.area_id, v.slot_no
               FROM customer_parcel_masked_view AS v
               WHERE (%s IS NULL OR v.status = %s)
               ORDER BY v.arrived_at DESC, v.parcel_id DESC""",
            (status, status),
        ).fetchall()

    rows = db.run(DB_ROLE_CUSTOMER, own, customer_id=customer_id)

    def extras(conn) -> dict[int, dict]:
        extra_rows = conn.execute(
            """SELECT p.parcel_id, p.tracking_no, p.pickup_code_enc, pr.picked_up_at,
                      EXISTS (
                          SELECT 1 FROM exception_record AS e
                          WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN'
                      ) AS has_open_exception
               FROM parcel AS p
               LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
               WHERE p.customer_id = %s""",
            (customer_id,),
        ).fetchall()
        return {item["parcel_id"]: item for item in extra_rows}

    extra = db.run(DB_ROLE_STAFF, extras)
    items = []
    for row in rows:
        info = extra.get(row["parcel_id"], {})
        pickup_code = None
        if row["status"] == ParcelStatus.WAITING and info.get("pickup_code_enc"):
            pickup_code = decrypt_pickup_code(info["pickup_code_enc"], settings.aes_key)
        item = _view_row(row)
        item["tracking_no"] = info.get("tracking_no")
        item["picked_up_at"] = iso(info.get("picked_up_at"))
        item["has_open_exception"] = flag(info.get("has_open_exception", False))
        item["pickup_code"] = pickup_code
        items.append(item)
    return {"items": items, "count": len(items)}


def get_my_parcel(
    db: Database,
    settings: Settings,
    *,
    customer_id: int,
    parcel_id: int,
    account_id: int,
    ip: str | None,
) -> dict:
    """本人包裹详情；越权访问写入 PERMISSION_DENIED 审计并返回 403。"""
    def own(conn) -> dict | None:
        return conn.execute(
            """SELECT v.parcel_id, v.company_name, v.customer_name,
                      v.masked_phone, v.status, v.arrived_at, v.area_id, v.slot_no
               FROM customer_parcel_masked_view AS v
               WHERE v.parcel_id = %s""",
            (parcel_id,),
        ).fetchone()

    row = db.run(DB_ROLE_CUSTOMER, own, customer_id=customer_id)
    if row is None:
        def deny(conn) -> None:
            owner = conn.execute(
                "SELECT customer_id FROM parcel WHERE parcel_id = %s", (parcel_id,)
            ).fetchone()
            if owner is None:
                raise ApiError(404, "包裹不存在")
            insert_audit(
                conn,
                actor_account_id=account_id,
                action=AuditAction.PERMISSION_DENIED.value,
                target_type=TargetType.PARCEL.value,
                target_id=parcel_id,
                result=AuditResult.DENIED.value,
                ip=ip,
                detail=f"客户尝试访问他人包裹（自有 customer_id={customer_id}）",
            )
            raise ApiError(403, "无权访问该包裹", commit=True)

        db.run(DB_ROLE_STAFF, deny)
        raise ApiError(403, "无权访问该包裹")

    def extra(conn) -> dict:
        info = conn.execute(
            """SELECT tracking_no, pickup_code_enc, status FROM parcel
               WHERE parcel_id = %s AND customer_id = %s""",
            (parcel_id, customer_id),
        ).fetchone()
        pickup = conn.execute(
            """SELECT pr.picked_up_at, e.name AS handled_by_name
               FROM pickup_record AS pr
               JOIN employee AS e ON e.employee_id = pr.handled_by
               WHERE pr.parcel_id = %s""",
            (parcel_id,),
        ).fetchone()
        exceptions = conn.execute(
            """SELECT exception_id, exception_type, description, status,
                      reported_at, resolved_at, resolution
               FROM exception_record WHERE parcel_id = %s
               ORDER BY exception_id DESC""",
            (parcel_id,),
        ).fetchall()
        events = conn.execute(
            """SELECT event_type, before_status, after_status, occurred_at, remark
               FROM parcel_event WHERE parcel_id = %s
               ORDER BY event_id ASC""",
            (parcel_id,),
        ).fetchall()
        return {
            "tracking_no": info["tracking_no"] if info else None,
            "pickup_code_enc": info["pickup_code_enc"] if info else None,
            "picked_up_at": iso(pickup["picked_up_at"]) if pickup else None,
            "handled_by_name": pickup["handled_by_name"] if pickup else None,
            "exceptions": [
                {
                    "exception_id": item["exception_id"],
                    "exception_type": item["exception_type"],
                    "description": item["description"],
                    "status": item["status"],
                    "reported_at": iso(item["reported_at"]),
                    "resolved_at": iso(item["resolved_at"]),
                    "resolution": item["resolution"],
                }
                for item in exceptions
            ],
            "events": [
                {
                    "event_type": item["event_type"],
                    "before_status": item["before_status"],
                    "after_status": item["after_status"],
                    "occurred_at": iso(item["occurred_at"]),
                    "remark": item["remark"],
                }
                for item in events
            ],
        }

    details = db.run(DB_ROLE_STAFF, extra)
    detail = _view_row(row)
    detail["tracking_no"] = details["tracking_no"]
    pickup_code = None
    if row["status"] == ParcelStatus.WAITING and details["pickup_code_enc"]:
        pickup_code = decrypt_pickup_code(details["pickup_code_enc"], settings.aes_key)
    detail["pickup_code"] = pickup_code
    detail["picked_up_at"] = details["picked_up_at"]
    detail["handled_by_name"] = details["handled_by_name"]
    detail["has_open_exception"] = any(
        item["status"] == "OPEN" for item in details["exceptions"]
    )
    detail["exceptions"] = details["exceptions"]
    detail["events"] = details["events"]
    return detail

"""统计分析：总览计数、公司统计视图、月度趋势、货位占用、滞留列表与安全事件统计。"""

from __future__ import annotations

from ..constants import DB_ROLE_STATS, DB_ROLE_STAFF, OVERDUE_DAYS
from ..db.connection import Database
from .serialize import iso, number


def overview(db: Database) -> dict:
    """工作台总览：包裹状态计数、今日入库、滞留、开放异常与货位占用。"""
    def work(conn) -> dict:
        row = conn.execute(
            """SELECT
                   (SELECT COUNT(*) FROM parcel WHERE status = 'WAITING') AS waiting_count,
                   (SELECT COUNT(*) FROM parcel WHERE status = 'PICKED_UP') AS picked_up_count,
                   (SELECT COUNT(*) FROM parcel WHERE status = 'RETURNED') AS returned_count,
                   (SELECT COUNT(*) FROM parcel) AS total_parcels,
                   (SELECT COUNT(*) FROM parcel
                    WHERE arrived_at >= date_trunc('day', CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Shanghai')
                          AT TIME ZONE 'Asia/Shanghai') AS today_inbound,
                   (SELECT COUNT(*) FROM parcel
                    WHERE status = 'WAITING'
                      AND arrived_at < CURRENT_TIMESTAMP - make_interval(days => %s)) AS overdue_count,
                   (SELECT COUNT(*) FROM exception_record WHERE status = 'OPEN') AS open_exception_count,
                   (SELECT COUNT(*) FROM exception_record) AS exception_count,
                   (SELECT COUNT(*) FROM storage_slot WHERE is_enabled) AS enabled_slot_count,
                   (SELECT COUNT(*) FROM parcel AS p
                    JOIN storage_slot AS s ON s.area_id = p.area_id AND s.slot_no = p.slot_no
                    WHERE p.status = 'WAITING' AND s.is_enabled) AS occupied_slot_count,
                   (SELECT COUNT(*) FROM customer) AS customer_count""",
            (OVERDUE_DAYS,),
        ).fetchone()
        data = dict(row)
        enabled = data["enabled_slot_count"]
        data["occupancy_percent"] = (
            round(100.0 * data["occupied_slot_count"] / enabled, 2) if enabled else 0.0
        )
        return data

    return db.run(DB_ROLE_STAFF, work)


def companies(db: Database) -> dict:
    """按快递公司统计视图（report_reader 只读角色）。"""
    def work(conn) -> list[dict]:
        return conn.execute(
            """SELECT company_id, company_name, inbound_count, picked_up_count,
                      waiting_count, returned_count, overdue_count
               FROM company_parcel_statistics_view
               ORDER BY company_id"""
        ).fetchall()

    rows = db.run(DB_ROLE_STATS, work)
    return {"items": [dict(row) for row in rows], "count": len(rows)}


def monthly(db: Database) -> dict:
    """按月统计入库数与取件数（Q9 口径：分别按 arrived_at / picked_up_at 聚合）。"""
    def work(conn) -> list[dict]:
        return conn.execute(
            """WITH inbound AS (
                   SELECT DATE_TRUNC('month', arrived_at AT TIME ZONE 'Asia/Shanghai') AS month,
                          COUNT(*) AS inbound_count
                   FROM parcel
                   GROUP BY 1
               ), picked AS (
                   SELECT DATE_TRUNC('month', picked_up_at AT TIME ZONE 'Asia/Shanghai') AS month,
                          COUNT(*) AS pickup_count
                   FROM pickup_record
                   GROUP BY 1
               )
               SELECT TO_CHAR(COALESCE(i.month, p.month), 'YYYY-MM') AS month,
                      COALESCE(i.inbound_count, 0) AS inbound_count,
                      COALESCE(p.pickup_count, 0) AS pickup_count
               FROM inbound AS i
               FULL JOIN picked AS p ON p.month = i.month
               ORDER BY month"""
        ).fetchall()

    rows = db.run(DB_ROLE_STAFF, work)
    return {"items": [dict(row) for row in rows], "count": len(rows)}


def occupancy(db: Database) -> dict:
    """各区域货位占用率（Q11 口径：分母只含启用货位）。"""
    def work(conn) -> list[dict]:
        return conn.execute(
            """SELECT a.area_id, a.area_name,
                      COUNT(s.slot_no) FILTER (WHERE s.is_enabled) AS enabled_slots,
                      COUNT(p.parcel_id) FILTER (WHERE s.is_enabled) AS occupied_slots,
                      ROUND(
                          100.0 * COUNT(p.parcel_id) FILTER (WHERE s.is_enabled)
                          / NULLIF(COUNT(s.slot_no) FILTER (WHERE s.is_enabled), 0), 2
                      ) AS occupancy_percent
               FROM storage_area AS a
               LEFT JOIN storage_slot AS s ON s.area_id = a.area_id
               LEFT JOIN parcel AS p ON p.area_id = s.area_id
                   AND p.slot_no = s.slot_no AND p.status = 'WAITING'
               GROUP BY a.area_id, a.area_name
               ORDER BY a.area_id"""
        ).fetchall()

    rows = db.run(DB_ROLE_STAFF, work)
    items = []
    for row in rows:
        items.append(
            {
                "area_id": row["area_id"],
                "area_name": row["area_name"],
                "enabled_slots": row["enabled_slots"],
                "occupied_slots": row["occupied_slots"],
                "occupancy_percent": number(row["occupancy_percent"]),
            }
        )
    return {"items": items, "count": len(items)}


def overdue(db: Database) -> dict:
    """超过 3 天仍未取件的包裹（overdue_parcels_view）。"""
    def work(conn) -> list[dict]:
        return conn.execute(
            """SELECT parcel_id, company_name, tracking_no, customer_name, masked_phone,
                      area_id, slot_no, arrived_at, has_open_exception,
                      FLOOR(EXTRACT(EPOCH FROM overdue_duration) / 86400)::int AS overdue_days
               FROM overdue_parcels_view
               ORDER BY arrived_at ASC, parcel_id ASC"""
        ).fetchall()

    rows = db.run(DB_ROLE_STAFF, work)
    items = [
        {
            "parcel_id": row["parcel_id"],
            "company_name": row["company_name"],
            "tracking_no": row["tracking_no"],
            "customer_name": row["customer_name"],
            "masked_phone": row["masked_phone"],
            "area_id": row["area_id"],
            "slot_no": row["slot_no"],
            "arrived_at": iso(row["arrived_at"]),
            "has_open_exception": row["has_open_exception"],
            "overdue_days": row["overdue_days"],
        }
        for row in rows
    ]
    return {"items": items, "count": len(items)}


def security(db: Database) -> dict:
    """安全事件统计：按日视图（report_reader）与近 7 天汇总（Q13 口径，只统计失败类）。"""
    def daily(conn) -> list[dict]:
        return conn.execute(
            """SELECT event_date, login_failures, pickup_verify_failures, permission_denials
               FROM security_event_statistics_view
               ORDER BY event_date DESC"""
        ).fetchall()

    def summary(conn) -> dict:
        return conn.execute(
            """SELECT
                   COUNT(*) FILTER (WHERE action = 'LOGIN') AS login_failures,
                   COUNT(*) FILTER (WHERE action = 'PICKUP_VERIFY_FAIL') AS pickup_verify_failures,
                   COUNT(*) FILTER (WHERE action = 'PERMISSION_DENIED') AS permission_denials
               FROM security_audit_log
               WHERE occurred_at >= CURRENT_TIMESTAMP - make_interval(days => 7)
                 AND occurred_at <= CURRENT_TIMESTAMP
                 AND result IN ('DENIED', 'FAILED')"""
        ).fetchone()

    day_rows = db.run(DB_ROLE_STATS, daily)
    week = db.run(DB_ROLE_STAFF, summary)
    return {
        "daily": [
            {
                "event_date": iso(row["event_date"]),
                "login_failures": row["login_failures"],
                "pickup_verify_failures": row["pickup_verify_failures"],
                "permission_denials": row["permission_denials"],
            }
            for row in day_rows
        ],
        "last_7_days": dict(week),
    }

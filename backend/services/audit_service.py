"""安全审计与登录尝试：只追加写入，查询用于管理员审计页面。"""

from __future__ import annotations

from psycopg import sql

from ..constants import DB_ROLE_ADMIN, DB_ROLE_STAFF
from ..db.connection import Database
from .serialize import iso


def insert_audit(
    conn,
    *,
    actor_account_id: int | None,
    action: str,
    target_type: str | None,
    target_id: int | None,
    result: str,
    ip: str | None = None,
    detail: str | None = None,
) -> None:
    """追加一条审计日志；哈希链字段由数据库触发器填写。"""
    conn.execute(
        """INSERT INTO security_audit_log (
               actor_account_id, action, target_type, target_id, result, ip_address, detail
           ) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (
            actor_account_id,
            action,
            target_type,
            target_id,
            result,
            ip,
            detail[:500] if detail else detail,
        ),
    )


def list_audit_logs(
    db: Database,
    *,
    action: str | None = None,
    result: str | None = None,
    target_type: str | None = None,
    actor: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """分页查询审计日志，按动作/结果/目标类型/操作者筛选。"""
    conditions: list[sql.Composable] = [sql.SQL("TRUE")]
    params: list[object] = []
    if action:
        conditions.append(sql.SQL("l.action = %s"))
        params.append(action)
    if result:
        conditions.append(sql.SQL("l.result = %s"))
        params.append(result)
    if target_type:
        conditions.append(sql.SQL("l.target_type = %s"))
        params.append(target_type)
    if actor:
        conditions.append(
            sql.SQL(
                "(a.username ILIKE %s ESCAPE '\\' OR CAST(l.actor_account_id AS TEXT) = %s)"
            )
        )
        params.extend([f"%{actor}%", actor])
    where = sql.SQL(" AND ").join(conditions)

    def work(conn) -> dict:
        total = conn.execute(
            sql.SQL(
                """SELECT COUNT(*) AS total
                   FROM security_audit_log AS l
                   LEFT JOIN account AS a ON a.account_id = l.actor_account_id
                   WHERE {}"""
            ).format(where),
            tuple(params),
        ).fetchone()["total"]
        rows = conn.execute(
            sql.SQL(
                """SELECT l.log_id, l.occurred_at, l.actor_account_id, a.username AS actor_username,
                          l.action, l.target_type, l.target_id, l.result, l.ip_address, l.detail,
                          l.prev_hash, l.row_hash
                   FROM security_audit_log AS l
                   LEFT JOIN account AS a ON a.account_id = l.actor_account_id
                   WHERE {}
                   ORDER BY l.log_id DESC
                   LIMIT %s OFFSET %s"""
            ).format(where),
            (*params, limit, offset),
        ).fetchall()
        return {
            "items": [
                {
                    "log_id": row["log_id"],
                    "occurred_at": iso(row["occurred_at"]),
                    "actor_account_id": row["actor_account_id"],
                    "actor_username": row["actor_username"],
                    "action": row["action"],
                    "target_type": row["target_type"],
                    "target_id": row["target_id"],
                    "result": row["result"],
                    "ip_address": row["ip_address"],
                    "detail": row["detail"],
                    "prev_hash": row["prev_hash"].strip(),
                    "row_hash": row["row_hash"].strip(),
                }
                for row in rows
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    return db.run(DB_ROLE_STAFF, work)


def verify_audit_chain(db: Database) -> dict:
    """调用数据库函数校验审计哈希链，返回首个断点与链尾信息。"""
    def work(conn) -> dict:
        bad = conn.execute("SELECT bad_log_id, problem FROM verify_audit_chain()").fetchone()
        totals = conn.execute(
            """SELECT COUNT(*) AS total_logs, COALESCE(MAX(log_id), 0) AS last_log_id
               FROM security_audit_log"""
        ).fetchone()
        head = conn.execute(
            "SELECT row_hash FROM security_audit_log ORDER BY log_id DESC LIMIT 1"
        ).fetchone()
        return {
            "valid": bad is None,
            "bad_log_id": bad["bad_log_id"] if bad else None,
            "problem": bad["problem"] if bad else None,
            "total_logs": totals["total_logs"],
            "last_log_id": totals["last_log_id"],
            "last_row_hash": head["row_hash"].strip() if head else None,
        }

    return db.run(DB_ROLE_ADMIN, work)


def list_login_attempts(
    db: Database,
    *,
    username: str | None = None,
    result: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """分页查询登录尝试记录。"""
    conditions: list[sql.Composable] = [sql.SQL("TRUE")]
    params: list[object] = []
    if username:
        conditions.append(sql.SQL("l.username_attempted ILIKE %s ESCAPE '\\'"))
        params.append(f"%{username}%")
    if result:
        conditions.append(sql.SQL("l.result = %s"))
        params.append(result)
    where = sql.SQL(" AND ").join(conditions)

    def work(conn) -> dict:
        total = conn.execute(
            sql.SQL("SELECT COUNT(*) AS total FROM login_attempt AS l WHERE {}").format(where),
            tuple(params),
        ).fetchone()["total"]
        rows = conn.execute(
            sql.SQL(
                """SELECT l.attempt_id, l.account_id, a.username AS account_username,
                          l.username_attempted, l.attempted_at, l.ip_address, l.result, l.reason
                   FROM login_attempt AS l
                   LEFT JOIN account AS a ON a.account_id = l.account_id
                   WHERE {}
                   ORDER BY l.attempt_id DESC
                   LIMIT %s OFFSET %s"""
            ).format(where),
            (*params, limit, offset),
        ).fetchall()
        return {
            "items": [
                {
                    "attempt_id": row["attempt_id"],
                    "account_id": row["account_id"],
                    "account_username": row["account_username"],
                    "username_attempted": row["username_attempted"],
                    "attempted_at": iso(row["attempted_at"]),
                    "ip_address": row["ip_address"],
                    "result": row["result"],
                    "reason": row["reason"],
                }
                for row in rows
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    return db.run(DB_ROLE_STAFF, work)

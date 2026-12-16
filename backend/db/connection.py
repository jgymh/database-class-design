"""单事务数据库访问：每个请求一条连接、一个事务，用 SET LOCAL ROLE 切换最小权限角色。"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from ..constants import DB_ROLE_STAFF
from .errors import TRANSIENT_SQLSTATES, ApiError, translate_db_error

T = TypeVar("T")


class Database:
    """应用登录账号的连接工厂；事务结束自动恢复角色与 RLS 上下文。"""

    def __init__(self, dsn: str):
        self.dsn = dsn

    def run(
        self,
        role: str,
        fn: Callable[[psycopg.Connection], T],
        *,
        customer_id: int | None = None,
        retries: int = 2,
    ) -> T:
        """在单一事务中执行 fn；死锁/序列化失败时整笔重试，失败按契约错误码抛出。"""
        last_error: ApiError | None = None
        for attempt in range(retries + 1):
            conn = psycopg.connect(self.dsn, row_factory=dict_row)
            try:
                conn.execute(
                    sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role))
                )
                if customer_id is not None:
                    conn.execute(
                        "SELECT set_config('app.current_customer_id', %s, TRUE)",
                        (str(customer_id),),
                    )
                result = fn(conn)
                conn.commit()
                return result
            except ApiError as error:
                if error.commit:
                    conn.commit()
                else:
                    conn.rollback()
                raise
            except psycopg.Error as exc:
                conn.rollback()
                state = exc.sqlstate
                if state in TRANSIENT_SQLSTATES and attempt < retries:
                    last_error = translate_db_error(exc)
                    continue
                raise translate_db_error(exc) from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        raise last_error or ApiError(500, "服务器内部错误")

    def audit_denied(
        self,
        *,
        actor_account_id: int | None,
        target_type: str | None,
        target_id: int | None,
        detail: str,
        ip: str | None,
    ) -> None:
        """独立事务写入 PERMISSION_DENIED 审计日志，不影响被拒绝请求本身。"""
        def work(conn: psycopg.Connection) -> None:
            conn.execute(
                """INSERT INTO security_audit_log (
                       actor_account_id, action, target_type, target_id, result, ip_address, detail
                   ) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (
                    actor_account_id,
                    "PERMISSION_DENIED",
                    target_type,
                    target_id,
                    "DENIED",
                    ip,
                    detail[:500],
                ),
            )

        self.run(DB_ROLE_STAFF, work)

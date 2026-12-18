"""单事务数据库访问：每次操作独立 MySQL 连接，按业务角色使用最小权限账号。

MySQL 8 没有后端可用的 SET LOCAL ROLE 与原生 RLS：四个数据库用户
（app_customer / app_staff / report_reader / app_admin）由 scripts/setup_app_roles.py
配置权限；本人包裹查询在同一事务内 SET @current_customer_id 驱动脱敏视图过滤。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar
from urllib.parse import unquote, urlparse

import pymysql
from pymysql.cursors import DictCursor

from ..constants import DB_ROLE_STAFF, role_user
from .errors import ApiError, is_db_error, is_transient, translate_db_error

T = TypeVar("T")


@dataclass(frozen=True)
class DbConfig:
    host: str
    port: int
    database: str
    password: str

    @classmethod
    def parse(cls, url: str) -> "DbConfig":
        parsed = urlparse(url)
        if parsed.scheme not in ("mysql", "mysql+pymysql"):
            raise RuntimeError("数据库连接须为 mysql://user:password@host:port/database")
        database = parsed.path.lstrip("/")
        if not parsed.hostname or not database:
            raise RuntimeError("数据库连接缺少主机或库名")
        return cls(
            host=parsed.hostname,
            port=parsed.port or 3306,
            database=database,
            password=unquote(parsed.password or ""),
        )


class Connection:
    """对 PyMySQL 连接的薄封装：统一 execute(...).fetchone()/fetchall() 字典行接口。"""

    def __init__(self, raw: pymysql.connections.Connection):
        self.raw = raw
        self.cursor = raw.cursor()

    def execute(self, sql: str, params: tuple | list | None = None):
        if params is None:
            self.cursor.execute(sql)
        else:
            self.cursor.execute(sql, params)
        return self.cursor

    def commit(self) -> None:
        self.raw.commit()

    def rollback(self) -> None:
        self.raw.rollback()

    def savepoint(self, name: str) -> None:
        self.execute(f"SAVEPOINT {name}")

    def rollback_to(self, name: str) -> None:
        self.execute(f"ROLLBACK TO SAVEPOINT {name}")

    def release(self, name: str) -> None:
        self.execute(f"RELEASE SAVEPOINT {name}")

    def drain(self) -> None:
        """消费存储过程 CALL 可能残留的额外结果集。"""
        while self.cursor.nextset():
            pass

    def close(self) -> None:
        try:
            self.cursor.close()
        finally:
            self.raw.close()


class Database:
    """按数据库角色选择 MySQL 用户；每个事务独立连接并在结束时回退上下文。"""

    def __init__(self, dsn: str):
        self.dsn = dsn
        self.config = DbConfig.parse(dsn)

    def _connect(self, role: str) -> Connection:
        raw = pymysql.connect(
            host=self.config.host,
            port=self.config.port,
            user=role_user(self.config.database, role),
            password=self.config.password,
            database=self.config.database,
            charset="utf8mb4",
            autocommit=True,
            cursorclass=DictCursor,
        )
        conn = Connection(raw)
        conn.execute("SET SESSION time_zone = '+08:00'")
        conn.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
        conn.execute("START TRANSACTION")
        return conn

    def run(
        self,
        role: str,
        fn: Callable[[Connection], T],
        *,
        customer_id: int | None = None,
        retries: int = 2,
    ) -> T:
        """在单一事务中执行 fn；死锁/锁等待时整笔重试，失败按契约错误码抛出。"""
        last_error: ApiError | None = None
        for attempt in range(retries + 1):
            conn = self._connect(role)
            try:
                if customer_id is not None:
                    conn.execute("SET @current_customer_id = %s", (int(customer_id),))
                result = fn(conn)
                conn.commit()
                return result
            except ApiError as error:
                if error.commit:
                    conn.commit()
                else:
                    conn.rollback()
                raise
            except pymysql.MySQLError as exc:
                conn.rollback()
                if is_transient(exc) and attempt < retries:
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
        def work(conn: Connection) -> None:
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

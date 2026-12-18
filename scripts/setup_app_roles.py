"""按库配置四类应用账号。已有账号必须通过口令校验，不重设口令。"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_common import load_env, parse_url  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.constants import role_user

DB_USERS = ["app_customer", "app_staff", "report_reader", "app_admin"]
ADMIN_TABLES = [
    "customer",
    "student_customer",
    "staff_customer",
    "employee",
    "courier_company",
    "storage_area",
    "storage_slot",
]
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


def _quote(user: str) -> str:
    return f"'{user}'@'localhost'"


def _run(cur, sql: str, params: tuple = ()) -> None:
    if params:
        cur.execute(sql, params)
    else:
        cur.execute(sql)


def _grant_common(cur, database: str, user: str) -> None:
    """app_staff 与 app_admin 共有的业务读写、过程执行与审计只追加权限。"""
    account = _quote(role_user(database, user))
    cur.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
        (database,),
    )
    for (name,) in cur.fetchall():
        if not IDENTIFIER_RE.fullmatch(name):
            raise ValueError("异常的表名")
        _run(cur, f"GRANT SELECT ON `{database}`.`{name}` TO {account}")
    for table in ("parcel", "exception_record"):
        _run(cur, f"GRANT INSERT, UPDATE ON `{database}`.`{table}` TO {account}")
    for table in (
        "pickup_record",
        "parcel_event",
        "login_attempt",
        "security_audit_log",
    ):
        _run(cur, f"GRANT INSERT ON `{database}`.`{table}` TO {account}")
    _run(
        cur,
        f"GRANT UPDATE (failed_attempts, locked_until) ON `{database}`.`account` TO {account}",
    )
    for procedure in ("sp_complete_pickup", "sp_register_inbound"):
        _run(
            cur,
            f"GRANT EXECUTE ON PROCEDURE `{database}`.`{procedure}` TO {account}",
        )
    _run(
        cur,
        f"GRANT EXECUTE ON FUNCTION `{database}`.`fn_audit_row_hash` TO {account}",
    )


def grant_privileges(cur, database: str, user: str) -> None:
    """为单个应用数据库账号授予目标库上的最小权限。"""
    if user == "app_customer":
        _run(
            cur,
            f"GRANT SELECT ON `{database}`.`customer_parcel_masked_view` TO {_quote(role_user(database, user))}",
        )
        return
    if user == "report_reader":
        for view in (
            "company_parcel_statistics_view",
            "security_event_statistics_view",
        ):
            _run(
                cur,
                f"GRANT SELECT ON `{database}`.`{view}` TO {_quote(role_user(database, user))}",
            )
        return
    if user == "app_staff":
        _grant_common(cur, database, user)
        return
    if user == "app_admin":
        _grant_common(cur, database, user)
        account = _quote(role_user(database, user))
        for table in ADMIN_TABLES:
            _run(
                cur,
                f"GRANT INSERT, UPDATE, DELETE ON `{database}`.`{table}` TO {account}",
            )
        _run(cur, f"GRANT INSERT ON `{database}`.`account` TO {account}")
        _run(
            cur,
            f"GRANT UPDATE (is_active, failed_attempts, locked_until) "
            f"ON `{database}`.`account` TO {account}",
        )
        return
    raise ValueError(f"未知应用账号：{user}")


def setup(admin_dsn: str, app_password: str, *, check: bool = False) -> dict:
    """创建或复核四个应用 MySQL 账号，并按目标库授权。"""
    if len(app_password) < 12:
        raise ValueError("APP_DB_PASSWORD 至少 12 个字符")
    cfg = parse_url(admin_dsn)
    database = cfg["database"]
    if not IDENTIFIER_RE.fullmatch(database):
        raise ValueError("数据库名只允许字母、数字与下划线")
    conn = pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT SCHEMA_NAME FROM information_schema.schemata WHERE SCHEMA_NAME = %s",
            (database,),
        )
        if cur.fetchone() is None:
            raise RuntimeError(f"目标数据库 {database} 不存在，请先执行 sql/00—60 脚本")
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = %s AND table_name = 'parcel'",
            (database,),
        )
        if cur.fetchone()[0] == 0:
            raise RuntimeError(
                f"目标数据库 {database} 尚未部署表结构，请先执行 sql/00—60"
            )
        if check:
            result = {}
            for user in DB_USERS:
                cur.execute(f"SHOW GRANTS FOR {_quote(role_user(database, user))}")
                result[role_user(database, user)] = [row[0] for row in cur.fetchall()]
            return {"database": database, "grants": result}
        for user in DB_USERS:
            name = role_user(database, user)
            cur.execute(
                "SELECT COUNT(*) FROM mysql.user WHERE User=%s AND Host='localhost'",
                (name,),
            )
            if cur.fetchone()[0]:
                with pymysql.connect(
                    host=cfg["host"], port=cfg["port"], user=name, password=app_password
                ) as existing:
                    with existing.cursor() as chk:
                        chk.execute("SELECT CURRENT_USER()")
                        if chk.fetchone()[0] != name + "@localhost":
                            raise RuntimeError("同名账号归属不明，停止授权")
            else:
                cur.execute(
                    f"CREATE USER {_quote(name)} IDENTIFIED BY %s", (app_password,)
                )
            grant_privileges(cur, database, user)
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=%s",
            (database,),
        )
        table_count = cur.fetchone()[0]
        return {
            "database": database,
            "users": [role_user(database, role) for role in DB_USERS],
            "tables_visible": table_count,
        }
    finally:
        conn.close()


def main() -> None:
    """从 .env 读取管理员连接和应用口令并部署账号权限。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--admin-dsn",
        help="管理员连接；默认读取 .env 的 B_DATABASE_URL（可临时覆盖执行环境）",
    )
    parser.add_argument("--check", action="store_true", help="只检查账号授权，不修改")
    args = parser.parse_args()
    load_env()
    admin_dsn = args.admin_dsn or os.environ.get("B_DATABASE_URL")
    password = os.environ.get("APP_DB_PASSWORD")
    if not admin_dsn:
        raise RuntimeError(
            "请在本地 .env 设置 B_DATABASE_URL（具备建用户与授权权限的 MySQL 管理员）"
        )
    if not password:
        raise RuntimeError("请在本地 .env 设置 APP_DB_PASSWORD（应用数据库账号口令）")
    result = setup(admin_dsn, password, check=args.check)
    if args.check:
        print(f"MySQL grants on {result['database']}:")
        for user, grants in result["grants"].items():
            print(f"[{user}]")
            for line in grants:
                print("  " + line)
        return
    print(
        f"MySQL app users ready on database {result['database']}: "
        + ", ".join(result["users"])
        + " (passwords from APP_DB_PASSWORD; not printed)"
    )


if __name__ == "__main__":
    main()

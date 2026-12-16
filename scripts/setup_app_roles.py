"""部署应用最小权限数据库角色：管理员维护组 app_admin 与应用登录账号 parcel_app。

组角色 app_staff / app_customer / report_reader 由 sql/60_security.sql 创建，本脚本不改其权限，
只补充管理员基础数据维护所需的 app_admin 组，并把 NOLOGIN 组角色授予应用登录账号。
可在同一集群的每个数据库上重复执行（GRANT 属于数据库级）。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_common import load_env  # noqa: E402

LOGIN_ROLE = "parcel_app"
ADMIN_ROLE = "app_admin"
GROUP_ROLES = ["app_customer", "app_staff", "report_reader"]
ADMIN_TABLES = [
    "account",
    "customer",
    "student_customer",
    "staff_customer",
    "employee",
    "courier_company",
    "storage_area",
    "storage_slot",
]
AUDIT_TABLES = ["security_audit_log", "login_attempt"]


def setup(admin_dsn: str, app_password: str) -> dict:
    """幂等创建角色与授权；管理员连接需具备 CREATEROLE 权限。"""
    if len(app_password) < 12:
        raise ValueError("APP_DB_PASSWORD 至少 12 个字符")
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        missing = [
            role
            for role in GROUP_ROLES
            if not conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
            ).fetchone()
        ]
        if missing:
            raise RuntimeError(
                "缺少组角色 "
                + ", ".join(missing)
                + "；请先按顺序执行 sql/00—60 脚本（scripts/run_b.py）"
            )
        for role in [ADMIN_ROLE, LOGIN_ROLE]:
            row = conn.execute(
                """SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
                   FROM pg_roles WHERE rolname = %s""",
                (role,),
            ).fetchone()
            if row is not None and any(row):
                raise RuntimeError(f"已有角色 {role} 具有过高集群权限，拒绝继续")
        admin_exists = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (ADMIN_ROLE,)
        ).fetchone()
        if not admin_exists:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(ADMIN_ROLE))
            )
        conn.execute(
            sql.SQL("GRANT {} TO {}").format(
                sql.Identifier("app_staff"), sql.Identifier(ADMIN_ROLE)
            )
        )
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
                sql.Identifier(ADMIN_ROLE)
            )
        )
        for table in ADMIN_TABLES:
            conn.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON {} TO {}").format(
                    sql.Identifier(table), sql.Identifier(ADMIN_ROLE)
                )
            )
        conn.execute(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                sql.Identifier(ADMIN_ROLE)
            )
        )
        for table in AUDIT_TABLES:
            conn.execute(
                sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON {} FROM {}").format(
                    sql.Identifier(table), sql.Identifier(ADMIN_ROLE)
                )
            )
        # 60_security.sql 只把哈希链校验函数授予 app_staff；管理员审计页以 app_admin 调用，
        # 由部署脚本单独授予（不改 B 的 SQL 脚本）。
        conn.execute(
            sql.SQL("GRANT EXECUTE ON FUNCTION public.verify_audit_chain() TO {}").format(
                sql.Identifier(ADMIN_ROLE)
            )
        )
        exists = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (LOGIN_ROLE,)
        ).fetchone()
        if exists:
            conn.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(LOGIN_ROLE), sql.Literal(app_password))
            )
        else:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(LOGIN_ROLE), sql.Literal(app_password))
            )
        for role in [*GROUP_ROLES, ADMIN_ROLE]:
            conn.execute(
                sql.SQL("GRANT {} TO {}").format(
                    sql.Identifier(role), sql.Identifier(LOGIN_ROLE)
                )
            )
        current_db = conn.execute("SELECT current_database()").fetchone()[0]
        owner = conn.execute(
            """SELECT tableowner FROM pg_tables
               WHERE schemaname = 'public' AND tablename = 'parcel'"""
        ).fetchone()
        return {
            "database": current_db,
            "login_role": LOGIN_ROLE,
            "admin_group": ADMIN_ROLE,
            "granted_groups": [*GROUP_ROLES, ADMIN_ROLE],
            "table_owner": owner[0] if owner else None,
        }


def main() -> None:
    """从 .env 读取管理员连接和应用登录口令并部署角色。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--admin-dsn",
        help="管理员连接；默认读取 .env 的 B_DATABASE_URL（可临时覆盖执行环境）",
    )
    parser.add_argument(
        "--check", action="store_true", help="只检查角色与授权，不修改"
    )
    args = parser.parse_args()
    load_env()
    admin_dsn = args.admin_dsn or os.environ.get("B_DATABASE_URL")
    password = os.environ.get("APP_DB_PASSWORD")
    if not admin_dsn:
        raise RuntimeError("请在本地 .env 设置 B_DATABASE_URL（具备 CREATEROLE 权限）")
    if not password:
        raise RuntimeError("请在本地 .env 设置 APP_DB_PASSWORD（应用登录口令）")
    if args.check:
        with psycopg.connect(admin_dsn, autocommit=True) as conn:
            roles = conn.execute(
                """SELECT rolname, rolcanlogin, rolsuper, rolbypassrls
                   FROM pg_roles WHERE rolname = ANY(%s) ORDER BY rolname""",
                ([LOGIN_ROLE, ADMIN_ROLE, *GROUP_ROLES],),
            ).fetchall()
        for row in roles:
            print(row)
        return
    result = setup(admin_dsn, password)
    print(
        f"Roles ready on database {result['database']}: {result['login_role']} -> "
        + ", ".join(result["granted_groups"])
        + f"; table owner remains {result['table_owner']}"
    )


if __name__ == "__main__":
    main()

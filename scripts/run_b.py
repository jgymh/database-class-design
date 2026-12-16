"""按契约顺序把 MySQL 8 SQL 脚本应用到一个新库或已有开发库；不会自动清库。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_common import ROOT, connect, load_env  # noqa: E402
from mysql_common import split  # noqa: E402

BASE_TABLES = [
    "account",
    "customer",
    "student_customer",
    "staff_customer",
    "employee",
    "courier_company",
    "storage_area",
    "storage_slot",
    "parcel",
    "pickup_record",
    "exception_record",
    "parcel_event",
    "login_attempt",
    "security_audit_log",
]
FOUNDATION = [
    "account",
    "customer",
    "employee",
    "courier_company",
    "storage_area",
    "storage_slot",
]
SCRIPTS = [
    "00_schema.sql",
    "10_constraints.sql",
    "20_seed.sql",
    "30_queries.sql",
    "40_views_indexes.sql",
    "50_transactions.sql",
    "60_security.sql",
]


def seed_state(conn) -> str:
    """区分空库、已初始化库和不完整数据；不靠单个账号表猜测。"""
    cur = conn.cursor()
    cur.execute(
        "SELECT table_name, table_rows FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"
    )
    existing = {row[0] for row in cur.fetchall()}
    counts = {}
    for table in BASE_TABLES:
        if table not in existing:
            counts[table] = 0
            continue
        cur.execute(f"SELECT COUNT(*) FROM `{table}`")
        counts[table] = int(cur.fetchone()[0])
    if not any(counts.values()):
        return "empty"
    if all(counts[table] > 0 for table in FOUNDATION):
        return "initialized"
    raise ValueError(
        "发现不完整的非空数据，已停止初始化；请使用新库，或明确选择 --definitions-only 仅部署对象"
    )


def apply_file(conn, name: str) -> None:
    path = os.path.join(ROOT, "sql", name)
    statements = split(path)
    cur = conn.cursor()
    for statement in statements:
        if name == "30_queries.sql":
            statement = statement.split("-- DML_EXAMPLES")[0].strip()
            if not statement:
                continue
        cur.execute(statement)
        while cur.nextset():
            pass
    if name not in ("20_seed.sql", "30_queries.sql"):
        cur.execute("SELECT 1")
    cur.close()


def main() -> None:
    """部署对象和示例数据；完整性对象缺失时明确停止。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--definitions-only",
        action="store_true",
        help="只部署对象，不导入数据或执行 DML 示例",
    )
    args = parser.parse_args()
    load_env()
    conn = connect(autocommit=True)
    try:
        state = seed_state(conn)
        for name in SCRIPTS:
            if args.definitions_only and name in ("20_seed.sql", "30_queries.sql"):
                print("SKIP " + name + ": definitions-only mode.")
                continue
            if name == "20_seed.sql" and seed_state(conn) == "initialized":
                print("SKIP 20_seed.sql: initialized data preserved; this does not assert seed counts.")
                continue
            apply_file(conn, name)
            if name == "00_schema.sql":
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'"
                )
                if int(cur.fetchone()[0]) != 14:
                    raise ValueError("00_schema.sql 部署后的基表数量不是 14")
            if name == "10_constraints.sql":
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND generation_expression <> ''"
                )
                if int(cur.fetchone()[0]) != 3:
                    raise ValueError("10_constraints.sql 部署后的生成列数量不是 3")
            print("APPLIED " + name)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM parcel")
        count = cur.fetchone()[0]
        print(
            f"Database objects checked against contract: {count} parcels; application acceptance remains separate."
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()

"""按契约顺序把 MySQL 8 SQL 脚本应用到空库；不会自动清库。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_common import ROOT, connect, load_env  # noqa: E402
from mysql_common import split  # noqa: E402

SCRIPTS = [
    "00_schema.sql",
    "10_constraints.sql",
    "20_seed.sql",
    "30_queries.sql",
    "40_views_indexes.sql",
    "50_transactions.sql",
    "60_security.sql",
]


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
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
            )
            if cur.fetchone()[0]:
                raise SystemExit(
                    "部署已停止。目标库中已有表或视图，未执行任何脚本。请指定新空库，已部署的应用可直接启动。"
                )
        for name in SCRIPTS:
            if args.definitions_only and name in ("20_seed.sql", "30_queries.sql"):
                print("SKIP " + name + ": definitions-only mode.")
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

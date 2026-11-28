"""按契约顺序应用 B 的 SQL；存在数据时跳过种子，绝不自动清库。"""

import argparse

import psycopg
from db_common import ROOT, connect
from schema_contract import assert_schema, dictionary_tables


def seed_state(conn: psycopg.Connection) -> str:
    """区分空库、已初始化库和不完整数据；不靠单个账号表猜测。"""
    from psycopg import sql

    counts = {
        table: conn.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table))
        ).fetchone()[0]
        for table in dictionary_tables()
    }
    if not any(counts.values()):
        return "empty"
    foundation = [
        "account",
        "customer",
        "employee",
        "courier_company",
        "storage_area",
        "storage_slot",
    ]
    if all(counts[table] > 0 for table in foundation):
        return "initialized"
    raise ValueError(
        "发现不完整的非空数据，已停止初始化；请使用新库，或明确选择 --definitions-only 仅部署对象"
    )


def main() -> None:
    """部署对象和示例数据，完整性检查失败时明确停止。"""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--definitions-only",
        action="store_true",
        help="只部署对象，不导入数据或执行 DML 示例",
    )
    args = parser.parse_args()
    with connect(autocommit=True) as conn:
        for name in [
            "00_schema.sql",
            "10_constraints.sql",
            "20_seed.sql",
            "30_queries.sql",
            "40_views_indexes.sql",
            "50_transactions.sql",
            "60_security.sql",
        ]:
            if args.definitions_only and name in ["20_seed.sql", "30_queries.sql"]:
                print("SKIP " + name + ": definitions-only mode.")
                continue
            if name == "20_seed.sql" and seed_state(conn) == "initialized":
                print(
                    "SKIP 20_seed.sql: initialized data preserved; this does not assert seed counts."
                )
                continue
            statement = (ROOT / "sql" / name).read_text(encoding="utf-8")
            if name == "30_queries.sql":
                statement = statement.split("-- DML_EXAMPLES")[0]
            conn.execute(statement)
            if name in ["00_schema.sql", "10_constraints.sql"]:
                assert_schema(conn, indexes=name == "10_constraints.sql")
            print("APPLIED " + name)
        count = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
        print(
            f"Database objects checked against contract: {count} parcels; application acceptance remains separate."
        )


if __name__ == "__main__":
    main()

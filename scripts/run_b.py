"""按契约顺序应用 B 的 SQL；存在数据时跳过种子，绝不自动清库。"""

from db_common import ROOT, connect


def main() -> None:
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
            if (
                name == "20_seed.sql"
                and conn.execute("SELECT EXISTS(SELECT 1 FROM account)").fetchone()[0]
            ):
                print("SKIP 20_seed.sql: business data already exists; no data reset.")
                continue
            conn.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
            print("APPLIED " + name)
        count = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
        print(f"Project database ready: {count} parcels. Secrets were not printed.")


if __name__ == "__main__":
    main()

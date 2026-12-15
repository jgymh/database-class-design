"""逐条运行真实 psql 查询供命令行复查。现场截图由用户在 DBeaver 完成。"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from psycopg.conninfo import conninfo_to_dict

from db_common import ROOT, load_env


def cases() -> dict[str, str]:
    """取用原始查询和专用验证库的可回滚实验。"""
    source = (ROOT / "sql/30_queries.sql").read_text(encoding="utf-8")
    queries = {}
    for block in re.split(r"(?=-- Q\d+ )", source)[1:]:
        key = block.split()[1]
        queries[key] = block.split("-- DML_EXAMPLES")[0].strip()
    runs = {k: queries[k] for k in ("Q7", "Q11", "Q13", "Q9", "Q12", "Q8")}
    runs[
        "S7"
    ] = """-- S7 脱敏视图，仅显示当前用户的部分结果
BEGIN;
SET LOCAL ROLE app_customer;
SET LOCAL app.current_customer_id = '1';
SELECT customer_id, masked_tracking_no, masked_phone, status
FROM customer_parcel_masked_view
ORDER BY parcel_id LIMIT 5;
ROLLBACK;"""
    runs[
        "T"
    ] = """-- 工作人员入库，核对状态及事件，回滚后检查有无残留
BEGIN;
SET LOCAL ROLE app_staff;
SELECT b_register_inbound(1,'TEST-GUI-STAFF',1,3,'32',
    REPEAT('e',64),'rollback-only probe',1);
SELECT CURRENT_USER, p.tracking_no, p.status, e.event_type
FROM parcel AS p JOIN parcel_event AS e USING (parcel_id)
WHERE p.tracking_no='TEST-GUI-STAFF';
ROLLBACK;
SELECT COUNT(*) AS residual_rows FROM parcel WHERE tracking_no='TEST-GUI-STAFF';"""
    runs[
        "S5"
    ] = """-- S5 工作人员无审计修改权限，预期两次权限拒绝
BEGIN;
SET LOCAL ROLE app_staff;
SELECT CURRENT_USER;
UPDATE security_audit_log SET detail='probe' WHERE FALSE;
ROLLBACK;
BEGIN;
SET LOCAL ROLE app_staff;
DELETE FROM security_audit_log WHERE FALSE;
ROLLBACK;"""
    runs[
        "S6"
    ] = """-- S6 仅专用验证库：事务内改动一条虚构日志，校验后回滚
BEGIN;
SELECT bad_log_id, problem FROM verify_audit_chain();
UPDATE security_audit_log SET detail='temporary integrity probe'
WHERE log_id=(SELECT MIN(log_id) FROM security_audit_log);
SELECT bad_log_id, problem FROM verify_audit_chain();
ROLLBACK;
SELECT bad_log_id, problem FROM verify_audit_chain();"""
    runs[
        "INDEX"
    ] = """-- 同一查询在索引前后的实际计划，回滚恢复索引
BEGIN;
DROP INDEX public.idx_parcel_customer_time;
EXPLAIN SELECT parcel_id, arrived_at FROM parcel
WHERE customer_id=1 ORDER BY arrived_at;
ROLLBACK;
EXPLAIN SELECT parcel_id, arrived_at FROM parcel
WHERE customer_id=1 ORDER BY arrived_at;"""
    runs[
        "GUI03"
    ] = """-- 业务与安全表清单
SELECT tablename
FROM pg_catalog.pg_tables
WHERE schemaname='public'
ORDER BY tablename;"""
    runs.update({k: v for k, v in queries.items() if k not in runs})
    return runs


def execute(key: str, query: str, db: str) -> bool:
    """在指定实验库使用 psql 执行单页，运行结束后不持有连接。"""
    load_env()
    cfg = conninfo_to_dict(os.environ["B_DATABASE_URL"])
    if not re.fullmatch(r"campus_parcel_b_verify_gui_[0-9]{8}", db):
        raise ValueError("只允许专用 GUI 验证库")
    exe = shutil.which("psql") or str(
        Path(os.environ["ProgramFiles"]) / "PostgreSQL/17/bin/psql.exe"
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "B_DATABASE_URL",
            "DATABASE_URL",
            "PICKUP_CODE_HMAC_KEY",
            "PICKUP_CODE_AES_KEY",
            "SEED_PASSWORD",
        }
    }
    env.update(
        PGHOST=cfg["host"],
        PGPORT=cfg.get("port", "5432"),
        PGUSER=cfg["user"],
        PGPASSWORD=cfg["password"],
        PGDATABASE=db,
        PGCLIENTENCODING="UTF8",
        PGOPTIONS="-c statement_timeout=8000 -c lock_timeout=2000 -c timezone=Asia/Shanghai",
    )
    if key.startswith("Q") and key in {"Q1", "Q8", "Q10"}:
        query = query.rstrip(";") + "\nLIMIT 6;  -- 仅展示前六行，完整结果见 CSV"
    result = subprocess.run(
        [
            exe,
            "-X",
            "-w",
            "-a",
            "-P",
            "pager=off",
            "-v",
            "VERBOSITY=sqlstate" if key == "S5" else "VERBOSITY=default",
            "-v",
            "ON_ERROR_STOP=off" if key == "S5" else "ON_ERROR_STOP=on",
            "-f",
            "-",
        ],
        input=(query + "\n").encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        timeout=25,
    )
    output = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    print(f"PostgreSQL   |   {db}   |   {key}   |   psql\n")
    print(output.rstrip())
    return result.returncode == 0 and (key != "S5" or output.count("42501") == 2)


def main() -> None:
    """回车下一页，输入编号跳转，退出时无数据写入。"""
    db = sys.argv[1]
    pages = cases()
    keys = list(pages)
    key = sys.argv[2].upper() if len(sys.argv) > 2 else "Q7"
    while True:
        if sys.stdout.isatty() and "--once" not in sys.argv:
            if os.name == "nt":
                import ctypes

                ctypes.windll.kernel32.SetConsoleTitleW(f"PostgreSQL  |  B  |  {key}")
            os.system("cls" if os.name == "nt" else "clear")
        ok = execute(key, pages[key], db)
        if "--once" in sys.argv:
            raise SystemExit(0 if ok else 1)
        if not ok:
            print("执行异常，请保留窗口。")
        selection = (
            input("\n回车下一页  |  输入编号重查  |  0 退出   > ").strip().upper()
        )
        if selection == "0":
            break
        key = (
            selection if selection in pages else keys[(keys.index(key) + 1) % len(keys)]
        )


if __name__ == "__main__":
    main()

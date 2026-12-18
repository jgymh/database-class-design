# -*- coding: utf-8 -*-
"""MySQL 8 版验收：从空库部署、Q1—Q13 导出、完整性/事务/并发/权限/哈希链实测。

用法：python scripts/validate_mysql.py
输出：assets/mysql_evidence/ 下的 CSV、test_records.json、delivery_checks.json、
      index_plans.json、environment.json、验收记录.md
所有输入、预期、实际结果由脚本实际执行后写入，不预填结论。
"""

import io, os, sys, csv, json, datetime, secrets
from pathlib import Path
import pymysql

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mysql_common import connect, deploy, ROOT, SQL_DIR, sandbox
from setup_app_roles import setup
from db_common import url_with_db
from mysql_checks import capture_plans, check_rollback, concurrency

EV = os.path.join(ROOT, "assets", "mysql_evidence")
os.makedirs(EV, exist_ok=True)

records = []


def rec(rid, expected, actual, note=""):
    ok = (
        (expected == actual)
        if not isinstance(expected, str)
        else (str(expected) == str(actual))
    )
    if isinstance(expected, str) and expected.startswith("~"):
        ok = expected[1:] in str(actual)
        actual = str(actual)
    records.append(
        {
            "id": rid,
            "expected": expected,
            "actual": actual,
            "pass": bool(ok),
            "note": note,
            "time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    )
    return ok


def q(cur, sql, args=None):
    cur.execute(sql, args)
    return cur.fetchall()


def errno_of(fn):
    try:
        fn()
        return "NO_ERROR"
    except pymysql.err.MySQLError as e:
        return e.args[0] if e.args else "ERR"


def validate(DB):
    plans = {}
    dep = deploy(DB, lambda cur, stage: capture_plans(cur, stage, plans))
    password = secrets.token_hex(20)
    setup(url_with_db(os.environ["B_DATABASE_URL"], DB), password)
    all_errs = [(f, e) for f, errs in dep for e in errs]
    rec("DEPLOY-EMPTY", 0, len(all_errs), "00→60 从空库执行")
    for f, errs in dep:
        rec("DEPLOY-" + f.split("_")[0], 0, len(errs), f)

    c = connect(DB)
    cur = c.cursor()
    q(cur, "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    env = {
        "dbms": q(cur, "SELECT VERSION()")[0][0],
        "database": DB,
        "isolation": q(cur, "SELECT @@transaction_isolation")[0][0],
        "charset": q(cur, "SELECT @@character_set_database")[0][0],
        "collation": q(cur, "SELECT @@collation_database")[0][0],
        "deployed_at": datetime.datetime.now()
        .astimezone()
        .isoformat(timespec="seconds"),
    }
    rec("ENV-VERSION", "8", env["dbms"].split(".")[0])
    rec("ENV-ISOLATION", "READ-COMMITTED", env["isolation"])
    rec("ENV-CHARSET", "utf8mb4", env["charset"])
    io.open(os.path.join(EV, "environment.json"), "w", encoding="utf-8").write(
        json.dumps(env, ensure_ascii=False, indent=2) + "\n"
    )

    # ---------- 2. 目录与契约核对 ----------
    tables = [r[0] for r in q(cur, "SHOW FULL TABLES WHERE Table_type='BASE TABLE'")]
    views = [r[0] for r in q(cur, "SHOW FULL TABLES WHERE Table_type='VIEW'")]
    cols = q(
        cur,
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=%s AND table_name IN (SELECT table_name FROM information_schema.tables WHERE table_schema=%s AND table_type='BASE TABLE' AND table_name<>'audit_chain_seq')",
        (DB, DB),
    )[0][0]
    checks = q(
        cur,
        "SELECT COUNT(*) FROM information_schema.check_constraints WHERE constraint_schema=%s",
        (DB,),
    )[0][0]
    rec("SCHEMA-TABLES", 15, len(tables), "14 业务与安全表 + audit_chain_seq 序列表")
    rec("SCHEMA-VIEWS", 5, len(views), "4 业务/安全视图 + v_audit_chain_check")
    rec("SCHEMA-COLUMNS", 90, cols, "87 业务字段 + 3 个 MySQL 生成列")
    rec("SCHEMA-ENUM-CHECKS", 14, checks, "12 处枚举 CHECK + 2 处一致性/时间 CHECK")
    gen = q(
        cur,
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=%s AND generation_expression <> ''",
        (DB,),
    )[0][0]
    rec("SCHEMA-GENERATED-COLUMNS", 3, gen, "替代 PG 部分索引的生成列")

    expected_counts = {
        "account": 44,
        "customer": 40,
        "student_customer": 30,
        "staff_customer": 10,
        "employee": 4,
        "courier_company": 4,
        "storage_area": 3,
        "storage_slot": 100,
        "parcel": 160,
        "pickup_record": 75,
        "exception_record": 12,
        "parcel_event": 268,
        "login_attempt": 20,
        "security_audit_log": 40,
    }
    counts = {}
    for t, n in expected_counts.items():
        counts[t] = q(cur, "SELECT COUNT(*) FROM `%s`" % t)[0][0]
        rec("SEED-" + t.upper(), n, counts[t])
    status = dict(q(cur, "SELECT status, COUNT(*) FROM parcel GROUP BY status"))
    rec(
        "SEED-STATUS",
        "70/75/15",
        "%s/%s/%s"
        % (status.get("WAITING"), status.get("PICKED_UP"), status.get("RETURNED")),
    )
    rec(
        "SEED-ZERO-USER",
        2,
        q(
            cur,
            "SELECT COUNT(*) FROM (SELECT c.customer_id FROM customer AS c LEFT JOIN parcel AS p ON p.customer_id=c.customer_id GROUP BY c.customer_id HAVING COUNT(p.parcel_id)=0) AS z",
        )[0][0],
    )
    rec(
        "SEED-EXCEPTION-EVENTS",
        0,
        q(
            cur,
            "SELECT (SELECT COUNT(*) FROM exception_record e JOIN parcel_event p ON p.parcel_id=e.parcel_id AND p.event_type='EXCEPTION_OPEN' WHERE e.reported_by<>p.operated_by) + (SELECT COUNT(*) FROM exception_record e JOIN parcel_event p ON p.parcel_id=e.parcel_id AND p.event_type='EXCEPTION_RESOLVE' WHERE e.resolved_by<>p.operated_by)",
        )[0][0],
    )

    # ---------- 3. Q1—Q13 导出 ----------
    qtext = io.open(os.path.join(SQL_DIR, "30_queries.sql"), encoding="utf-8").read()
    blocks = {}
    results = {}
    import re

    for m in re.finditer(
        r"-- (Q\d+) [^\n]*\n(.*?)(?=\n-- Q\d+|\n-- DML_)", qtext, re.S
    ):
        blocks[m.group(1)] = m.group(2).strip().rstrip(";")
    csv_rows = {}
    for k in sorted(blocks, key=lambda x: int(x[1:])):
        sql = blocks[k]
        cur.execute(sql)
        rows = cur.fetchall()
        results[k] = rows
        head = [d[0] for d in cur.description]
        with io.open(
            os.path.join(EV, k + "_result.csv"), "w", encoding="utf-8-sig", newline=""
        ) as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)
        csv_rows[k] = {"rows": len(rows), "columns": head}
        rec(
            k + "-EXECUTES",
            "~rows",
            str(len(rows)) + " rows",
            "导出 " + k + "_result.csv",
        )
    rec("Q-COUNT", 13, len(results))
    rec(
        "Q8-VIEW",
        sorted(r[0] for r in results["Q8"]),
        sorted(r[0] for r in q(cur, "SELECT parcel_id FROM overdue_parcels_view")),
    )
    rec(
        "Q4-VIEW",
        counts["parcel"],
        int(
            q(cur, "SELECT SUM(inbound_count) FROM company_parcel_statistics_view")[0][
                0
            ]
        ),
    )
    oracle = {"Q1": 70, "Q8": 53, "Q12": 6}
    for k, n in oracle.items():
        rec(k + "-ORACLE", n, csv_rows[k]["rows"])
    # Q7/Q9/Q11/Q13 口径
    rec(
        "Q7-INCLUDES-ZERO-USERS",
        4.0,
        float(
            q(
                cur,
                "SELECT AVG(cnt) FROM (SELECT c.customer_id, COUNT(p.parcel_id) cnt FROM customer c LEFT JOIN parcel p ON p.customer_id=c.customer_id GROUP BY c.customer_id) t",
            )[0][0]
        ),
    )
    q9_total = sum(
        int(r[1])
        for r in list(
            csv.reader(io.open(os.path.join(EV, "Q9_result.csv"), encoding="utf-8-sig"))
        )[1:]
    )
    rec("Q9-INBOUND-TOTAL", 160, q9_total)
    failures = dict(
        q(
            cur,
            "SELECT action, COUNT(*) FROM security_audit_log WHERE occurred_at BETWEEN DATE_SUB(NOW(6), INTERVAL 7 DAY) AND NOW(6) AND result IN ('DENIED','FAILED') GROUP BY action",
        )
    )
    rec(
        "Q13-ON-FAILED-RESULTS",
        [
            failures.get(k, 0)
            for k in ("LOGIN", "PICKUP_VERIFY_FAIL", "PERMISSION_DENIED")
        ],
        list(map(int, results["Q13"][0])),
    )
    rec(
        "Q11-ENABLED",
        q(cur, "SELECT COUNT(*) FROM storage_slot WHERE is_enabled=1")[0][0],
        int(sum(row[2] for row in results["Q11"])),
    )
    rec("Q11-OCCUPIED", status["WAITING"], int(sum(row[3] for row in results["Q11"])))

    # ---------- 4. 完整性拒绝用例（MySQL errno） ----------
    cases = [
        (
            "I-01",
            1062,
            lambda: q(
                cur,
                "INSERT INTO account (account_id, username, password_hash, pwd_algo, role) VALUES (1,'dup','x','argon2id_v1','CUSTOMER')",
            ),
        ),
        (
            "I-02",
            1452,
            lambda: q(
                cur,
                "INSERT INTO customer (customer_id, account_id, name, phone, customer_type) VALUES (999,99999,'x','1','STUDENT')",
            ),
        ),
        (
            "I-03",
            3819,
            lambda: q(
                cur,
                "INSERT INTO account (username, password_hash, pwd_algo, role) VALUES ('bad_role','x','argon2id_v1','HACKER')",
            ),
        ),
        (
            "I-04",
            3819,
            lambda: q(cur, "UPDATE parcel SET status='UNKNOWN' WHERE parcel_id=1"),
        ),
        (
            "I-05",
            1062,
            lambda: q(
                cur,
                "INSERT INTO parcel (company_id, tracking_no, customer_id, area_id, slot_no, pickup_code_hash, pickup_code_enc, status, arrived_at, received_by) SELECT company_id, tracking_no, customer_id, area_id, slot_no, pickup_code_hash, pickup_code_enc, status, arrived_at, received_by FROM parcel WHERE parcel_id=1",
            ),
        ),
        (
            "I-06",
            1062,
            lambda: q(
                cur,
                "UPDATE parcel SET pickup_code_hash=%s WHERE parcel_id=1",
                (
                    q(cur, "SELECT pickup_code_hash FROM parcel WHERE parcel_id=2")[0][
                        0
                    ],
                ),
            ),
        ),
        (
            "I-07",
            3819,
            lambda: q(
                cur,
                "INSERT INTO exception_record (parcel_id, exception_type, description, status, reported_by, reported_at, resolved_by, resolved_at, resolution) VALUES (1,'OTHER','x','RESOLVED',1,NOW(6),NULL,NULL,NULL)",
            ),
        ),
        ("I-08", 1451, lambda: q(cur, "DELETE FROM customer WHERE customer_id=1")),
        (
            "I-09",
            1062,
            lambda: q(
                cur,
                "INSERT INTO exception_record (parcel_id, exception_type, description, status, reported_by, reported_at) SELECT parcel_id,'OTHER','x','OPEN',1,NOW(6) FROM exception_record WHERE status='OPEN' LIMIT 1",
            ),
        ),
    ]
    for rid, exp, fn in cases:
        rec(rid, str(exp), str(errno_of(fn)), "MySQL errno")

    # ---------- 5. 事务与审计链 ----------
    try:
        q(cur, "SET time_zone='+00:00'")
        rec("AUDIT-UTC", 0, len(q(cur, "SELECT * FROM v_audit_chain_check")))
    finally:
        q(cur, "SET time_zone='+08:00'")
    check_rollback(c, cur, rec)
    rec("AUDIT-CHAIN-BASELINE", 0, len(q(cur, "SELECT * FROM v_audit_chain_check")))
    before = q(cur, "SELECT COUNT(*) FROM security_audit_log")[0][0]
    # 篡改 detail 后哈希链应检出
    min_log = q(cur, "SELECT MIN(log_id) FROM security_audit_log")[0][0]
    c.begin()
    q(
        cur,
        "UPDATE security_audit_log SET detail=CONCAT(detail,' TAMPER') WHERE log_id=%s",
        (min_log,),
    )
    bad = q(cur, "SELECT bad_log_id, problem FROM v_audit_chain_check")
    rec(
        "S6-TAMPER-DETECTED",
        "~ROW_HASH_MISMATCH",
        str(bad[0][1]) if bad else "NOT_DETECTED",
    )
    c.rollback()
    rec("S6-RESTORE", 0, len(q(cur, "SELECT * FROM v_audit_chain_check")))
    c.begin()
    q(cur, "DELETE FROM security_audit_log ORDER BY log_id DESC LIMIT 1")
    rec(
        "S6-ANCHOR-LIMITATION",
        [before - 1, 0],
        [
            q(cur, "SELECT COUNT(*) FROM security_audit_log")[0][0],
            len(q(cur, "SELECT * FROM v_audit_chain_check")),
        ],
        "仅靠内部链接检查无法发现尾删",
    )
    c.rollback()

    # 独立成功用例使用 24 号，回滚到并发实验的共同基线。
    q(cur, "START TRANSACTION")
    q(cur, "CALL sp_complete_pickup(24, 2)")
    st = q(cur, "SELECT status FROM parcel WHERE parcel_id=24")[0][0]
    pr = q(cur, "SELECT COUNT(*) FROM pickup_record WHERE parcel_id=24")[0][0]
    ev = q(
        cur,
        "SELECT COUNT(*) FROM parcel_event WHERE parcel_id=24 AND event_type='PICKUP'",
    )[0][0]
    au = q(
        cur,
        "SELECT COUNT(*) FROM security_audit_log WHERE action='PICKUP' AND target_id=24",
    )[0][0]
    rec("T-SUCCESS-STATUS", "PICKED_UP", st)
    rec("T-SUCCESS-RECORD", 1, pr)
    rec("T-SUCCESS-EVENT", 1, ev)
    rec("T-SUCCESS-AUDIT", 1, au)
    rec(
        "T-AUDIT-AFTER",
        before + 1,
        q(cur, "SELECT COUNT(*) FROM security_audit_log")[0][0],
    )
    rec(
        "T-REPEAT-PICKUP",
        "1644",
        str(errno_of(lambda: q(cur, "CALL sp_complete_pickup(24, 2)"))),
        "SIGNAL SQLSTATE 45000 / errno 1644：Parcel is not waiting",
    )

    c.rollback()
    concurrency(DB, Path(EV), rec)
    rec(
        "X-FINAL-STATUS",
        {"WAITING": 69, "PICKED_UP": 76, "RETURNED": 15},
        dict(q(cur, "SELECT status,COUNT(*) FROM parcel GROUP BY status")),
    )
    for role, view, allowed, negative in [
        (
            "app_staff",
            "parcel",
            160,
            [
                (
                    "S5-STAFF-CANNOT-UPDATE-AUDIT",
                    "UPDATE security_audit_log SET detail=detail WHERE 1=0",
                ),
                ("S5-STAFF-CANNOT-DELETE-LOGIN", "DELETE FROM login_attempt WHERE 1=0"),
            ],
        ),
        (
            "app_customer",
            "customer_parcel_masked_view",
            12,
            [
                (
                    "S7-CUSTOMER-CANNOT-READ-ACCOUNT",
                    "SELECT password_hash FROM account WHERE 1=0",
                )
            ],
        ),
        (
            "report_reader",
            "company_parcel_statistics_view",
            4,
            [("S7-READER-ONLY-VIEWS", "SELECT * FROM parcel WHERE 1=0")],
        ),
    ]:
        with connect(DB, role, password) as limited, limited.cursor() as cu:
            rec("CONNECT-" + role, DB, q(cu, "SELECT DATABASE()")[0][0])
            if role == "app_customer":
                rec(
                    "S7-NO-CONTEXT",
                    0,
                    q(cu, "SELECT COUNT(*) FROM customer_parcel_masked_view")[0][0],
                )
                q(cu, "SET @current_customer_id=1")
                rec(
                    "S7-MASKED-VIEW-OWNER",
                    [1],
                    [
                        r[0]
                        for r in q(
                            cu,
                            "SELECT DISTINCT customer_id FROM customer_parcel_masked_view",
                        )
                    ],
                )
            rec("ALLOW-" + role, allowed, q(cu, "SELECT COUNT(*) FROM " + view)[0][0])
            for label, stmt in negative:
                rec(label, 1142, errno_of(lambda: q(cu, stmt)), stmt)
    sensitive = q(
        cur,
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=%s AND column_name IN ('password_hash','pickup_code_hash','pickup_code_enc') AND table_name IN (SELECT table_name FROM information_schema.views WHERE table_schema=%s)",
        (DB, DB),
    )[0][0]
    rec("S7-VIEW-NO-SECRETS", 0, sensitive)

    (Path(EV) / "index_plans.json").write_text(
        json.dumps(plans, ensure_ascii=False, indent=2), encoding="utf8"
    )
    for key, data in plans.items():
        rec("PLAN-ROWS-" + key, data["before"]["ids"], data["after"]["ids"])
        rec(
            "PLAN-INDEX-" + key,
            [False, True],
            [key in data[k]["indexes"] for k in ("before", "after")],
        )
    c.close()
    with sandbox("verify") as second:
        dep2 = deploy(second)
        rec("REDEPLOY-EMPTY", 0, sum(len(e) for _, e in dep2))
        with connect(second) as c2, c2.cursor() as cu2:
            rec("REDEPLOY-PARCELS", 160, q(cu2, "SELECT COUNT(*) FROM parcel")[0][0])
    # ---------- 写证据 ----------
    io.open(os.path.join(EV, "test_records.json"), "w", encoding="utf-8").write(
        json.dumps(
            {
                "dbms": "MySQL " + env["dbms"],
                "database": DB,
                "total": len(records),
                "passed": sum(1 for r in records if r["pass"]),
                "records": records,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    io.open(os.path.join(EV, "delivery_checks.json"), "w", encoding="utf-8").write(
        json.dumps(
            {
                "deploy": [
                    {"file": f, "errors": [e[0] for e in errs]} for f, errs in dep
                ],
                "redeploy": [
                    {"file": f, "errors": [e[0] for e in errs]} for f, errs in dep2
                ],
                "csv_exports": csv_rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )

    passed = sum(1 for r in records if r["pass"])
    lines = [
        "# MySQL 8 数据库验收记录",
        "",
        "环境：MySQL %s，库 `%s`，隔离级别 %s，utf8mb4。"
        % (env["dbms"], DB, env["isolation"]),
        "本次 %d 项记录，%d 项通过。完整输入、预期、实际结果和执行时间见 `test_records.json`。"
        % (len(records), passed),
        "",
        "以下记录由脚本实际执行；CSV 为查询导出结果，不代表人工评审或 C 的端到端验收。",
        "",
        "| 编号 | 预期 | 实际摘要 | 结论 |",
        "| --- | --- | --- | --- |",
    ]
    for r in records:
        lines.append(
            "| %s | %s | %s | %s |"
            % (
                r["id"],
                str(r["expected"])[:60],
                str(r["actual"])[:80].replace("|", "/"),
                "通过" if r["pass"] else "未通过",
            )
        )
    io.open(os.path.join(EV, "验收记录.md"), "w", encoding="utf-8").write(
        "\n".join(lines) + "\n"
    )
    print(
        "TOTAL=%d PASSED=%d FAILED=%d" % (len(records), passed, len(records) - passed)
    )
    for r in records:
        if not r["pass"]:
            print(
                "  FAIL",
                r["id"],
                "expected",
                str(r["expected"])[:50],
                "actual",
                str(r["actual"])[:90],
            )
    return int(passed != len(records))


if __name__ == "__main__":
    with sandbox("verify") as db:
        sys.exit(validate(db))

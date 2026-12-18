"""真实读写、回滚和行锁检查。所有操作均限于新建的验收库。"""

import datetime
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import pymysql
from mysql_common import connect


def get(cur, sql):
    cur.execute(sql)
    return cur.fetchall()


def capture_plans(cur, stage, plans):
    queries = {
        "idx_parcel_customer_time": "SELECT parcel_id, arrived_at FROM parcel WHERE customer_id=1 ORDER BY arrived_at",
        "idx_parcel_status_time": "SELECT parcel_id FROM parcel WHERE status='WAITING' AND arrived_at < DATE_SUB(NOW(6), INTERVAL 3 DAY)",
    }
    if stage == "before":
        cur.execute("SET timestamp=UNIX_TIMESTAMP()")
    get(cur, "ANALYZE TABLE parcel")
    indexes = sorted({r[2] for r in get(cur, "SHOW INDEX FROM parcel")})
    for key, sql in queries.items():
        plan = json.loads(get(cur, "EXPLAIN FORMAT=JSON " + sql)[0][0])
        ids = sorted(r[0] for r in get(cur, sql))
        plans.setdefault(key, {"sql": sql})[stage] = dict(
            plan=plan,
            ids=ids,
            indexes=indexes,
            as_of=str(get(cur, "SELECT NOW()")[0][0]),
        )
    if stage == "after":
        cur.execute("SET timestamp=DEFAULT")


def check_rollback(c, cur, rec):
    snapshot = """SELECT status,waiting_slot_key IS NOT NULL as occupied,
        (SELECT COUNT(*) FROM pickup_record WHERE parcel_id=20),
        (SELECT COUNT(*) FROM parcel_event WHERE parcel_id=20 AND event_type='PICKUP'),
        (SELECT COUNT(*) FROM security_audit_log WHERE target_id=20 AND action='PICKUP')
        FROM parcel WHERE parcel_id=20"""

    def check(table, action, call, snap):
        before = get(cur, snap)
        cur.execute(f"""CREATE TRIGGER review_fail_{action} BEFORE INSERT ON {table} FOR EACH ROW
            BEGIN IF NEW.{("action" if action == "PICKUP" else "event_type")}='{action}' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='ReviewSimulatedFailure'; END IF; END""")
        try:
            c.begin()
            try:
                cur.execute(call)
            except pymysql.MySQLError as e:
                rec(
                    "ROLLBACK-ERROR-" + action,
                    [1644, "ReviewSimulatedFailure"],
                    list(e.args),
                )
            else:
                raise RuntimeError("未触发模拟错误")
            inside = get(cur, snap)
            c.rollback()
            after = get(cur, snap)
            expected = ("PICKED_UP", 0, 1, 1, 0) if action == "PICKUP" else (161, 268)
            rec("ROLLBACK-INSIDE-" + action, expected, inside[0])
            rec("ROLLBACK-AFTER-" + action, before[0], after[0])
        finally:
            c.rollback()
            cur.execute("DROP TRIGGER review_fail_" + action)

    check("security_audit_log", "PICKUP", "CALL sp_complete_pickup(20,2)", snapshot)
    slot = get(
        cur,
        "SELECT area_id,slot_no FROM storage_slot s WHERE is_enabled=1 AND NOT EXISTS (SELECT 1 FROM parcel p WHERE p.area_id=s.area_id AND p.slot_no=s.slot_no AND p.status='WAITING') ORDER BY area_id,slot_no LIMIT 1",
    )[0]
    check(
        "parcel_event",
        "INBOUND",
        cur.mogrify(
            "CALL sp_register_inbound(1,'REVIEW-ROLLBACK',1,%s,%s,REPEAT('a',64),'v1:xxx',2,@newid)",
            slot,
        ),
        "SELECT COUNT(*),(SELECT COUNT(*) FROM parcel_event) FROM parcel",
    )
    try:
        c.begin()
        cur.execute(
            "INSERT INTO parcel (company_id,tracking_no,customer_id,area_id,slot_no,pickup_code_hash,pickup_code_enc,status,arrived_at,received_by) SELECT company_id,'REVIEW-SLOT-ONLY',customer_id,area_id,slot_no,REPEAT('b',64),pickup_code_enc,status,arrived_at,received_by FROM parcel WHERE parcel_id=1"
        )
    except pymysql.IntegrityError as e:
        rec("I-SLOT-ONLY", [1062, True], [e.args[0], "uq_waiting_slot" in str(e)])
    else:
        rec("I-SLOT-ONLY", 1062, "允许重复占位")
    finally:
        c.rollback()


def concurrency(database, output, rec):
    with ExitStack() as stack:
        a, b, o = [stack.enter_context(connect(database)) for _ in range(3)]
        for conn in (a, b):
            get(conn.cursor(), "SET innodb_lock_wait_timeout=5")
        rec("X-SESSIONS", 3, len({a.thread_id(), b.thread_id(), o.thread_id()}))
        run_sessions(a, b, o, rec, output)


def run_sessions(a, b, o, rec, output):
    logs = []

    def step(conn, query):
        name = "ABO"[[a, b, o].index(conn)]
        row = dict(
            connection=name, started=datetime.datetime.now().isoformat(), sql=query
        )
        logs.append(row)
        try:
            with conn.cursor() as cur:
                cur.execute(query)
                row["result"] = cur.fetchall()
        except pymysql.MySQLError as e:
            row["error"] = e.args
            if e.args[0] not in (1213, 1644):
                raise
        row["ended"] = datetime.datetime.now().isoformat()
        print(name, query[:48], row.get("result", row.get("error")))
        return row

    def wait():
        sql = (
            """SELECT wt.PROCESSLIST_ID AS waiting,bt.PROCESSLIST_ID AS blocking FROM performance_schema.data_lock_waits w JOIN performance_schema.threads wt ON w.REQUESTING_THREAD_ID=wt.THREAD_ID JOIN performance_schema.threads bt ON w.BLOCKING_THREAD_ID=bt.THREAD_ID WHERE wt.PROCESSLIST_ID IN (%s,%s)"""
            % (a.thread_id(), b.thread_id())
        )
        with o.cursor() as cur:
            for i in range(100):
                if get(cur, sql):
                    result = step(o, sql)
                    if result["result"]:
                        return result
                time.sleep(0.02)
            raise RuntimeError("no wait")

    def lock(c, i):
        return step(c, f"SELECT parcel_id FROM parcel WHERE parcel_id={i} FOR UPDATE")

    for c in [a, b]:
        step(c, "SELECT CONNECTION_ID(),VERSION(),@@transaction_isolation,@@time_zone")
    step(
        o,
        "SELECT action,COUNT(*) FROM security_audit_log WHERE occurred_at BETWEEN DATE_SUB(NOW(6), INTERVAL 7 DAY) AND NOW(6) AND result IN ('DENIED','FAILED') GROUP BY action ORDER BY action",
    )
    with ThreadPoolExecutor(1) as pool:
        step(a, "START TRANSACTION")
        lock(a, 20)
        step(b, "START TRANSACTION")
        f = pool.submit(step, b, "CALL sp_complete_pickup(20,2)")
        wait()
        step(a, "CALL sp_complete_pickup(20,2)")
        step(a, "COMMIT")
        rec("X-A-SECOND-REJECTED", 1644, f.result()["error"][0])
        step(b, "ROLLBACK")
        result = step(
            o,
            "SELECT status,(SELECT COUNT(*) FROM pickup_record WHERE parcel_id=20) FROM parcel WHERE parcel_id=20",
        )
        rec("X-A-ONE-SUCCESS", ("PICKED_UP", 1), result["result"][0])
        step(a, "START TRANSACTION")
        step(a, "UPDATE parcel SET status='PICKED_UP' WHERE parcel_id=21")
        rec(
            "X-B-OWN-WRITE",
            "PICKED_UP",
            step(a, "SELECT status FROM parcel WHERE parcel_id=21")["result"][0][0],
        )
        step(b, "START TRANSACTION")
        rec(
            "X-B-NO-DIRTY-READ",
            "WAITING",
            step(b, "SELECT status FROM parcel WHERE parcel_id=21")["result"][0][0],
        )
        step(a, "ROLLBACK")
        rec(
            "X-B-AFTER-ROLLBACK",
            "WAITING",
            step(b, "SELECT status FROM parcel WHERE parcel_id=21")["result"][0][0],
        )
        step(b, "COMMIT")
        step(a, "START TRANSACTION")
        step(b, "START TRANSACTION")
        lock(a, 22)
        lock(b, 23)
        f = pool.submit(lock, a, 23)
        wait()
        r = lock(b, 22)
        s = f.result()
        rec("X-C-DEADLOCK", [1213], [v["error"][0] for v in (r, s) if "error" in v])
        for c, t in [(a, s), (b, r)]:
            step(c, "ROLLBACK" if "error" in t else "COMMIT")
        restart = len(logs)
        step(a, "START TRANSACTION")
        step(b, "START TRANSACTION")
        lock(a, 22)
        f = pool.submit(lock, b, 22)
        wait()
        lock(a, 23)
        step(a, "COMMIT")
        f.result()
        lock(b, 23)
        step(b, "COMMIT")

    rec(
        "X-C-ORDERED-RETRY",
        ["A", "B"],
        [
            e["connection"]
            for e in logs[restart:]
            if e["sql"] == "COMMIT" and "error" not in e
        ],
    )
    rec("X-ERRORS", [1213, 1644], sorted(e["error"][0] for e in logs if "error" in e))
    (output / "concurrency.json").write_text(
        json.dumps(
            dict(timezone="+08:00", events=logs),
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf8",
    )

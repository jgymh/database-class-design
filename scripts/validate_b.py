"""在新建专用数据库中复现 B 的 SQL、约束、权限和双会话实验。"""

import csv
import base64
import hashlib
import hmac
import io
import json
import os
import re
import threading
import time
from datetime import datetime

import psycopg
from psycopg import sql
from argon2 import PasswordHasher
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from db_common import ROOT, connect
from verify_audit import verify as independent_audit_verify

EVIDENCE = ROOT / "assets/b_evidence"
RECORDS = []


def record(
    case: str, input_text: str, expected: object, actual: object, passed: bool = True
) -> None:
    entry = dict(
        case=case,
        input=input_text,
        expected=expected,
        actual=actual,
        passed=bool(passed),
        tested_by="B automation",
        timestamp=datetime.now().isoformat(),
    )
    RECORDS.append(entry)
    (EVIDENCE / "test_records.json").write_text(
        json.dumps(RECORDS, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(f"{'PASS' if passed else 'FAIL'} {case}")
    if not passed:
        raise AssertionError(f"{case}: {actual}")


def fetch(
    conn: psycopg.Connection, statement: str, params: tuple | None = None
) -> list[tuple]:
    return conn.execute(statement, params).fetchall()


def expect_reject(
    conn: psycopg.Connection, case: str, statement: str, state: str
) -> None:
    try:
        with conn.transaction():
            conn.execute(statement)
            raise AssertionError(f"{case}: invalid write was accepted")
    except psycopg.Error as exc:
        record(
            case,
            statement,
            f"SQLSTATE {state}",
            dict(sqlstate=exc.sqlstate, message=exc.diag.message_primary),
            exc.sqlstate == state,
        )


def schema_and_data(conn: psycopg.Connection) -> None:
    dictionary = (ROOT / "docs/04_数据字典.md").read_text(encoding="utf-8-sig")
    mismatches, table_names = [], []
    for block in re.split(r"^## ", dictionary, flags=re.M)[1:]:
        heading = re.match(r"\d+\. `([a-z_]+)`", block)
        if not heading:
            continue
        table = heading[1]
        table_names.append(table)
        expected = []
        for line in block.splitlines():
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 5 and re.fullmatch(r"`[a-z_]+`", cells[0]):
                expected.append((cells[0].strip("`"), cells[1], cells[2] != "是"))
        actual = fetch(
            conn,
            """SELECT a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull
            FROM pg_attribute AS a JOIN pg_class AS c ON c.oid=a.attrelid
            JOIN pg_namespace AS n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND c.relname=%s AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY a.attnum""",
            (table,),
        )
        normalized = []
        for name, typ, not_null in actual:
            typ = typ.replace("character varying", "VARCHAR").replace(
                "character", "CHAR"
            )
            typ = typ.replace("timestamp with time zone", "TIMESTAMPTZ").upper()
            normalized.append((name, typ, not_null))
        if expected != normalized:
            mismatches.append(dict(table=table, expected=expected, actual=normalized))
    record(
        "SCHEMA-14",
        "Compare PostgreSQL catalog with A data dictionary",
        "14 identical table layouts",
        dict(tables=len(table_names), mismatches=mismatches),
        len(table_names) == 14 and not mismatches,
    )
    counts = {
        table: conn.execute(
            sql.SQL("SELECT COUNT(*) FROM {} ").format(sql.Identifier(table))
        ).fetchone()[0]
        for table in table_names
    }
    expected_counts = dict(
        account=44,
        customer=40,
        student_customer=30,
        staff_customer=10,
        employee=4,
        courier_company=4,
        storage_area=3,
        storage_slot=100,
        parcel=160,
        pickup_record=75,
        exception_record=12,
        parcel_event=250,
        login_attempt=20,
        security_audit_log=40,
    )
    record(
        "SEED-COUNTS",
        "COUNT each business/security table",
        expected_counts,
        counts,
        counts == expected_counts,
    )
    states = dict(fetch(conn, "SELECT status, COUNT(*) FROM parcel GROUP BY status"))
    record(
        "SEED-STATUS",
        "Parcel status distribution",
        dict(WAITING=70, PICKED_UP=75, RETURNED=15),
        states,
        states == dict(WAITING=70, PICKED_UP=75, RETURNED=15),
    )
    zero_users = fetch(
        conn,
        "SELECT c.customer_id FROM customer AS c WHERE NOT EXISTS (SELECT 1 FROM parcel AS p WHERE p.customer_id=c.customer_id)",
    )
    record(
        "SEED-ZERO",
        "Find users with no parcels",
        "Includes zero-parcel users",
        zero_users,
        len(zero_users) > 0,
    )
    chain = fetch(conn, "SELECT bad_log_id, problem FROM verify_audit_chain()")
    record("AUDIT-INITIAL", "verify_audit_chain()", [], chain, chain == [])
    independent = independent_audit_verify(conn)
    record(
        "AUDIT-INDEPENDENT",
        "Python hashlib reserializes UTC microseconds and recomputes every SHA-256",
        "40 valid rows",
        independent,
        independent["valid"] and independent["row_count"] == 40,
    )
    hmac_key = bytes.fromhex(os.environ["PICKUP_CODE_HMAC_KEY"])
    aes_key = bytes.fromhex(os.environ["PICKUP_CODE_AES_KEY"])
    crypto_ok = True
    for digest, encrypted in fetch(
        conn, "SELECT pickup_code_hash,pickup_code_enc FROM parcel"
    ):
        if not encrypted.startswith("v1:"):
            crypto_ok = False
            break
        decoded = base64.urlsafe_b64decode(encrypted[3:])
        plain = AESGCM(aes_key).decrypt(decoded[:12], decoded[12:], None)
        crypto_ok &= hmac.compare_digest(
            digest, hmac.new(hmac_key, plain, hashlib.sha256).hexdigest()
        )
    account_hash = conn.execute(
        "SELECT password_hash FROM account WHERE account_id=1"
    ).fetchone()[0]
    password_ok = PasswordHasher().verify(account_hash, os.environ["SEED_PASSWORD"])
    record(
        "SEED-CRYPTO",
        "Decrypt 160 fixture codes and compare HMAC; verify fixture Argon2id password",
        "All valid; no plaintext codes/passwords printed",
        dict(codes_checked=160, valid=crypto_ok, password_verified=password_ok),
        crypto_ok and password_ok,
    )


def query_evidence(conn: psycopg.Connection) -> None:
    query_text = (ROOT / "sql/30_queries.sql").read_text(encoding="utf-8")
    blocks = re.split(r"(?=-- Q\d+ )", query_text)[1:]
    results = {}
    for block in blocks:
        case = re.match(r"-- (Q\d+) ", block)[1]
        block = block.split("-- DML_EXAMPLES")[0]
        cursor = conn.execute(block)
        rows = cursor.fetchall()
        names = [column.name for column in cursor.description]
        results[case] = rows
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(names)
        writer.writerows(rows)
        (EVIDENCE / f"{case}_result.csv").write_text(
            buffer.getvalue(), encoding="utf-8-sig", newline=""
        )
        record(
            case,
            block.strip(),
            "Query executes; independently checked below",
            dict(columns=names, rows=rows, row_count=len(rows)),
        )
    expected_q1 = conn.execute(
        "SELECT COUNT(*) FROM parcel WHERE status='WAITING'"
    ).fetchone()[0]
    record(
        "QUERY-ORACLE",
        "Independent seed totals, zero-inclusive average, monthly totals, enabled slot capacity, audit failure totals",
        "Q1=70; Q5/Q7 user 1; Q6 company 4; Q9 totals160/75; Q11 capacity97/occupied70; Q12=6; Q13=10/10/8",
        dict(
            q1=len(results["Q1"]),
            q5=results["Q5"],
            q6=results["Q6"],
            q7=results["Q7"],
            q9=results["Q9"],
            q11=results["Q11"],
            q12=len(results["Q12"]),
            q13=results["Q13"],
        ),
        len(results["Q1"]) == expected_q1 == 70
        and [r[0] for r in results["Q2"]] == [1, 4, 7, 10]
        and len(results["Q3"]) == 12
        and len(results["Q8"]) == 53
        and [r[0] for r in results["Q10"]] == list(range(1, 39))
        and [r[0] for r in results["Q5"]] == [1]
        and [r[0] for r in results["Q6"]] == [4]
        and [r[0] for r in results["Q7"]] == [1]
        and sum(r[1] for r in results["Q9"]) == 160
        and sum(r[2] for r in results["Q9"]) == 75
        and sum(r[2] for r in results["Q11"]) == 97
        and sum(r[3] for r in results["Q11"]) == 70
        and len(results["Q12"]) == 6
        and results["Q13"] == [(10, 10, 8)],
    )


def integrity(conn: psycopg.Connection) -> None:
    tests = [
        (
            "I-01-USER",
            "INSERT INTO account (username,password_hash,pwd_algo,role) SELECT username,password_hash,pwd_algo,role FROM account WHERE account_id=1",
            "23505",
        ),
        (
            "I-01-STUDENT",
            "INSERT INTO student_customer (customer_id,student_no) SELECT 31,student_no FROM student_customer WHERE customer_id=1",
            "23505",
        ),
        (
            "I-01-STAFF",
            "INSERT INTO staff_customer (customer_id,staff_no) SELECT 1,staff_no FROM staff_customer WHERE customer_id=31",
            "23505",
        ),
        (
            "I-02",
            "UPDATE parcel SET tracking_no=(SELECT tracking_no FROM parcel WHERE parcel_id=1),company_id=1 WHERE parcel_id=20",
            "23505",
        ),
        (
            "I-03-CUSTOMER",
            "UPDATE parcel SET customer_id=999999 WHERE parcel_id=20",
            "23503",
        ),
        (
            "I-03-SLOT",
            "UPDATE parcel SET slot_no='UNKNOWN' WHERE parcel_id=20",
            "23503",
        ),
        ("I-04", "UPDATE parcel SET status='INVALID' WHERE parcel_id=20", "23514"),
        (
            "I-05",
            "UPDATE parcel SET area_id=1,slot_no='02' WHERE parcel_id=20",
            "23505",
        ),
        (
            "I-CODE",
            "UPDATE parcel SET pickup_code_hash=(SELECT pickup_code_hash FROM parcel WHERE parcel_id=21) WHERE parcel_id=20",
            "23505",
        ),
        (
            "I-06",
            "INSERT INTO pickup_record (parcel_id,handled_by,picked_up_at) VALUES (71,1,CURRENT_TIMESTAMP)",
            "23505",
        ),
        (
            "I-07",
            "INSERT INTO exception_record (parcel_id,exception_type,description,status,reported_by,reported_at) VALUES (1,'OTHER','constraint probe','OPEN',1,CURRENT_TIMESTAMP)",
            "23505",
        ),
        (
            "I-08",
            "UPDATE exception_record SET resolved_at=reported_at-INTERVAL '1 second' WHERE exception_id=7",
            "23514",
        ),
        ("I-09", "DELETE FROM courier_company WHERE company_id=1", "23503"),
        (
            "I-RESOLUTION",
            "UPDATE exception_record SET status='RESOLVED' WHERE exception_id=1",
            "23514",
        ),
    ]
    for args in tests:
        expect_reject(conn, *args)


def transactions(conn: psycopg.Connection) -> None:
    conn.execute("BEGIN")
    try:
        new_id = conn.execute(
            """SELECT b_register_inbound(1,'TEST-INBOUND-SUCCESS',1,3,'32',
            repeat('d',64),'database-only positive transaction probe',1)"""
        ).fetchone()[0]
        result = conn.execute(
            """SELECT status, area_id, slot_no,
            (SELECT COUNT(*) FROM parcel_event WHERE parcel_id=%s AND event_type='INBOUND')
            FROM parcel WHERE parcel_id=%s""",
            (new_id, new_id),
        ).fetchone()
        record(
            "T-INBOUND-SUCCESS",
            "Register inbound to enabled free slot 3/32; ROLLBACK",
            "WAITING / 3 / 32 / one inbound event",
            result,
            result == ("WAITING", 3, "32", 1),
        )
    finally:
        conn.execute("ROLLBACK")
    # 外层显式回滚：实验只留证据，不改变该阶段基线。
    conn.execute("BEGIN")
    try:
        conn.execute("SELECT b_complete_pickup(20,1)")
        values = conn.execute(
            """SELECT p.status,
            (SELECT COUNT(*) FROM pickup_record WHERE parcel_id=20),
            (SELECT COUNT(*) FROM parcel_event WHERE parcel_id=20 AND event_type='PICKUP'),
            (SELECT COUNT(*) FROM security_audit_log WHERE target_id=20 AND action='PICKUP')
            FROM parcel AS p WHERE p.parcel_id=20"""
        ).fetchone()
        record(
            "T-SUCCESS",
            "BEGIN; SELECT b_complete_pickup(20,1); inspect four writes; ROLLBACK",
            "PICKED_UP / 1 / 1 / 1",
            values,
            values == ("PICKED_UP", 1, 1, 1),
        )
    finally:
        conn.execute("ROLLBACK")
    conn.execute("BEGIN")
    try:
        conn.execute(
            """CREATE FUNCTION pg_temp.b_fail_event() RETURNS TRIGGER LANGUAGE plpgsql
            AS $$ BEGIN RAISE EXCEPTION 'B forced event failure'; END $$"""
        )
        conn.execute(
            "CREATE TRIGGER trg_b_force_failure BEFORE INSERT ON parcel_event FOR EACH ROW EXECUTE FUNCTION pg_temp.b_fail_event()"
        )
        try:
            with conn.transaction():
                conn.execute("SELECT b_complete_pickup(20,1)")
        except psycopg.Error as exc:
            code = exc.sqlstate
        else:
            raise AssertionError("Forced pickup event failure did not happen")
        values = conn.execute(
            """SELECT status,
            (SELECT COUNT(*) FROM pickup_record WHERE parcel_id=20),
            (SELECT COUNT(*) FROM security_audit_log WHERE target_id=20 AND action='PICKUP')
            FROM parcel WHERE parcel_id=20"""
        ).fetchone()
        record(
            "T-01",
            "Force parcel_event INSERT failure during pickup",
            "P0001; WAITING / 0 / 0",
            dict(sqlstate=code, after=values),
            code == "P0001" and values == ("WAITING", 0, 0),
        )
        # 同一故障触发器用于验证入库的包裹写入不会残留。
        try:
            with conn.transaction():
                conn.execute(
                    """SELECT b_register_inbound(1,'TEST-ROLLBACK',1,3,'32',
                    repeat('a',64),'database-only rollback probe',1)"""
                )
        except psycopg.Error as exc:
            code = exc.sqlstate
        else:
            raise AssertionError("Forced inbound event failure did not happen")
        count = conn.execute(
            "SELECT COUNT(*) FROM parcel WHERE tracking_no='TEST-ROLLBACK'"
        ).fetchone()[0]
        record(
            "T-02",
            "Force event failure after inbound INSERT",
            "P0001; no parcel left",
            dict(sqlstate=code, remaining=count),
            code == "P0001" and count == 0,
        )
    finally:
        conn.execute("ROLLBACK")
    expect_reject(conn, "T-OPEN", "SELECT b_complete_pickup(1,1)", "23514")
    expect_reject(
        conn,
        "T-DISABLED-SLOT",
        "SELECT b_register_inbound(1,'TEST-DISABLED',1,1,'34',repeat('b',64),'database-only probe',1)",
        "23514",
    )
    conn.execute("BEGIN")
    try:
        conn.execute(
            """CREATE FUNCTION pg_temp.b_fail_audit() RETURNS TRIGGER LANGUAGE plpgsql
            AS $$ BEGIN RAISE EXCEPTION 'B forced audit failure'; END $$"""
        )
        conn.execute(
            "CREATE TRIGGER trg_b_audit_failure BEFORE INSERT ON security_audit_log FOR EACH ROW EXECUTE FUNCTION pg_temp.b_fail_audit()"
        )
        try:
            with conn.transaction():
                conn.execute("SELECT b_complete_pickup(26,1)")
        except psycopg.Error as exc:
            code = exc.sqlstate
        else:
            raise AssertionError("Forced audit failure did not happen")
        state = conn.execute(
            """SELECT status,
            (SELECT COUNT(*) FROM pickup_record WHERE parcel_id=26),
            (SELECT COUNT(*) FROM parcel_event WHERE parcel_id=26 AND event_type='PICKUP'),
            (SELECT COUNT(*) FROM security_audit_log WHERE target_id=26 AND action='PICKUP')
            FROM parcel WHERE parcel_id=26"""
        ).fetchone()
        record(
            "T-AUDIT-ROLLBACK",
            "Force audit INSERT failure after pickup record/status/event writes",
            "P0001; WAITING / 0 / 0 / 0",
            dict(sqlstate=code, state=state),
            code == "P0001" and state == ("WAITING", 0, 0, 0),
        )
    finally:
        conn.execute("ROLLBACK")


def views_and_seed_guard(conn: psycopg.Connection) -> None:
    company_totals = conn.execute(
        "SELECT SUM(inbound_count),SUM(waiting_count),SUM(picked_up_count),SUM(returned_count) FROM company_parcel_statistics_view"
    ).fetchone()
    base_totals = conn.execute(
        "SELECT COUNT(*),COUNT(*) FILTER(WHERE status='WAITING'),COUNT(*) FILTER(WHERE status='PICKED_UP'),COUNT(*) FILTER(WHERE status='RETURNED') FROM parcel"
    ).fetchone()
    overdue_view = conn.execute(
        "SELECT COUNT(parcel_id) FROM overdue_parcels_view"
    ).fetchone()[0]
    overdue_base = conn.execute(
        "SELECT COUNT(*) FROM parcel WHERE status='WAITING' AND arrived_at<CURRENT_TIMESTAMP-INTERVAL '3 days'"
    ).fetchone()[0]
    record(
        "VIEW-BASE-CONSISTENCY",
        "Compare company and overdue views against base-table aggregates",
        "Same totals and overdue count",
        dict(
            company_view=company_totals,
            base=base_totals,
            overdue_view=overdue_view,
            overdue_base=overdue_base,
        ),
        company_totals == base_totals and overdue_view == overdue_base,
    )
    before = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
    try:
        conn.execute((ROOT / "sql/20_seed.sql").read_text(encoding="utf-8"))
    except psycopg.Error as exc:
        code = exc.sqlstate
        conn.execute("ROLLBACK")
    else:
        raise AssertionError("Seed guard did not reject non-empty database")
    after = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
    record(
        "SEED-GUARD",
        "Execute seed SQL again against non-empty business database",
        "P0001; data count unchanged",
        dict(sqlstate=code, before=before, after=after),
        code == "P0001" and before == after == 160,
    )


def security(conn: psycopg.Connection) -> None:
    conn.execute("BEGIN")
    try:
        conn.execute("SET LOCAL ROLE app_staff")
        conn.execute("SELECT b_complete_pickup(25,1)")
        value = conn.execute("SELECT status FROM parcel WHERE parcel_id=25").fetchone()[
            0
        ]
        record(
            "T-STAFF-ROLE",
            "Trusted staff role executes database-side pickup; ROLLBACK",
            "PICKED_UP",
            value,
            value == "PICKED_UP",
        )
    finally:
        conn.execute("ROLLBACK")
    for table in ["security_audit_log", "login_attempt"]:
        for operation in ["UPDATE", "DELETE", "TRUNCATE"]:
            statement = {
                "UPDATE": f"UPDATE {table} SET {('detail' if table=='security_audit_log' else 'reason')}='forbidden' WHERE FALSE",
                "DELETE": f"DELETE FROM {table} WHERE FALSE",
                "TRUNCATE": f"TRUNCATE {table}",
            }[operation]
            expect_reject(
                conn,
                f"S5-{table}-{operation}",
                "SET LOCAL ROLE app_staff; " + statement,
                "42501",
            )
    conn.execute("BEGIN")
    try:
        first = conn.execute("SELECT MIN(log_id) FROM security_audit_log").fetchone()[0]
        conn.execute(
            "UPDATE security_audit_log SET detail='B authorized tamper probe' WHERE log_id=%s",
            (first,),
        )
        breaks = fetch(conn, "SELECT bad_log_id, problem FROM verify_audit_chain()")
        record(
            "S6",
            "Owner modifies first audit detail; verify; ROLLBACK",
            "First modified row is identified",
            breaks,
            breaks == [(first, "ROW_HASH_MISMATCH")],
        )
    finally:
        conn.execute("ROLLBACK")
    anchor = independent_audit_verify(conn)
    conn.execute("BEGIN")
    try:
        conn.execute(
            "DELETE FROM security_audit_log WHERE log_id=(SELECT MAX(log_id) FROM security_audit_log)"
        )
        unanchored = independent_audit_verify(conn)
        anchored = independent_audit_verify(conn, anchor)
        record(
            "AUDIT-TAIL-BOUNDARY",
            "Owner deletes tail; compare plain chain check and prior anchor; ROLLBACK",
            "Plain chain cannot detect tail deletion; archived anchor detects it",
            dict(unanchored=unanchored, anchored=anchored),
            unanchored["valid"] and not anchored["valid"],
        )
    finally:
        conn.execute("ROLLBACK")
    expect_reject(
        conn,
        "AUDIT-ISOLATION",
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ; INSERT INTO security_audit_log(action,result) VALUES ('LOGIN','FAILED')",
        "0A000",
    )
    views = [
        "overdue_parcels_view",
        "company_parcel_statistics_view",
        "customer_parcel_masked_view",
        "security_event_statistics_view",
    ]
    columns = fetch(
        conn,
        "SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=ANY(%s)",
        (views,),
    )
    forbidden = {"password_hash", "pickup_code_hash", "pickup_code_enc", "phone"}
    masked = fetch(conn, "SELECT masked_phone FROM overdue_parcels_view")
    phones = {r[0] for r in fetch(conn, "SELECT phone FROM customer")}
    record(
        "S7-DB-VIEWS",
        "Inspect all four view columns and masked phone output",
        "No secret fields or full phone output",
        dict(columns=columns, masked_sample=masked[:3]),
        not any(c in forbidden for _, c in columns)
        and all(p[0] not in phones for p in masked),
    )
    conn.execute("BEGIN")
    try:
        conn.execute("SET LOCAL ROLE app_customer")
        missing = conn.execute("SELECT COUNT(parcel_id) FROM parcel").fetchone()[0]
        conn.execute("SELECT set_config('app.current_customer_id','1',TRUE)")
        own = conn.execute("SELECT COUNT(parcel_id) FROM parcel").fetchone()[0]
        other = conn.execute(
            "SELECT COUNT(parcel_id) FROM parcel WHERE customer_id=2"
        ).fetchone()[0]
        view_own = conn.execute(
            "SELECT COUNT(parcel_id) FROM customer_parcel_masked_view"
        ).fetchone()[0]
        record(
            "RLS-OWNER",
            "app_customer: missing context -> set local customer 1 -> query another customer",
            "0 / 12 / 0 / 12",
            (missing, own, other, view_own),
            (missing, own, other, view_own) == (0, 12, 0, 12),
        )
    finally:
        conn.execute("ROLLBACK")
    expect_reject(
        conn,
        "P-CUSTOMER-SECRET",
        "SET LOCAL ROLE app_customer; SELECT pickup_code_enc FROM parcel",
        "42501",
    )
    expect_reject(
        conn,
        "P-READER-BASE",
        "SET LOCAL ROLE report_reader; SELECT parcel_id FROM parcel",
        "42501",
    )
    conn.execute("BEGIN")
    try:
        conn.execute("SET LOCAL ROLE report_reader")
        total = conn.execute(
            "SELECT SUM(inbound_count) FROM company_parcel_statistics_view"
        ).fetchone()[0]
        record(
            "P-READER-VIEW",
            "report_reader reads company aggregate",
            "160",
            total,
            total == 160,
        )
    finally:
        conn.execute("ROLLBACK")


def concurrency(dsn: str, observer: psycopg.Connection) -> None:
    t1, t2 = psycopg.connect(dsn), psycopg.connect(dsn)
    errors = []
    try:
        t1.execute("SET statement_timeout='8s'")
        t2.execute("SET statement_timeout='8s'")
        t1.execute("SELECT b_complete_pickup(20,1)")
        pid1, pid2 = t1.info.backend_pid, t2.info.backend_pid

        def competing_pickup() -> None:
            try:
                t2.execute("SELECT b_complete_pickup(20,2)")
                t2.commit()
                errors.append("UNEXPECTED_SUCCESS")
            except psycopg.Error as exc:
                errors.append(exc.sqlstate)
                t2.rollback()

        worker = threading.Thread(target=competing_pickup)
        worker.start()
        wait = []
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            wait = fetch(
                observer,
                "SELECT wait_event_type, pg_blocking_pids(pid) FROM pg_stat_activity WHERE pid=%s",
                (pid2,),
            )
            if wait and wait[0][0] == "Lock" and pid1 in wait[0][1]:
                break
            time.sleep(0.03)
        blocked = bool(wait and wait[0][0] == "Lock" and pid1 in wait[0][1])
        t1.commit()
        worker.join(10)
        final = observer.execute(
            "SELECT status,(SELECT COUNT(*) FROM pickup_record WHERE parcel_id=20) FROM parcel WHERE parcel_id=20"
        ).fetchone()
        record(
            "X-A",
            "T1 pickup20 holds row lock; T2 pickup20 waits; T1 COMMIT; T2 rechecks",
            "Observed lock, 23514 conflict, exactly one pickup",
            dict(t1_pid=pid1, t2_pid=pid2, wait=wait, sqlstates=errors, final=final),
            blocked
            and errors == ["23514"]
            and final == ("PICKED_UP", 1)
            and not worker.is_alive(),
        )
        t1.execute("UPDATE parcel SET status='RETURNED' WHERE parcel_id=21")
        t2.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        visible = t2.execute("SELECT status FROM parcel WHERE parcel_id=21").fetchone()[
            0
        ]
        t2.rollback()
        t1.rollback()
        after = observer.execute(
            "SELECT status FROM parcel WHERE parcel_id=21"
        ).fetchone()[0]
        record(
            "X-B",
            "T1 changes21 without COMMIT; T2 READ COMMITTED reads; T1 ROLLBACK",
            "WAITING before/after",
            (visible, after),
            (visible, after) == ("WAITING", "WAITING"),
        )
    finally:
        t1.close()
        t2.close()
    t1, t2 = psycopg.connect(dsn), psycopg.connect(dsn)
    outcomes = []
    try:
        for c in [t1, t2]:
            c.execute("SET deadlock_timeout='100ms'")
            c.execute("SET statement_timeout='8s'")
        t1.execute("SELECT parcel_id FROM parcel WHERE parcel_id=22 FOR UPDATE")
        t2.execute("SELECT parcel_id FROM parcel WHERE parcel_id=23 FOR UPDATE")
        barrier = threading.Barrier(2)

        def opposite(conn: psycopg.Connection, parcel: int) -> None:
            barrier.wait(timeout=5)
            try:
                conn.execute(
                    "SELECT parcel_id FROM parcel WHERE parcel_id=%s FOR UPDATE",
                    (parcel,),
                )
                conn.commit()
                outcomes.append(dict(pid=conn.info.backend_pid, result="COMMITTED"))
            except psycopg.Error as exc:
                outcomes.append(
                    dict(
                        pid=conn.info.backend_pid,
                        result=exc.sqlstate,
                        detail=exc.diag.message_detail,
                    )
                )
                conn.rollback()

        threads = [
            threading.Thread(target=opposite, args=(t1, 23)),
            threading.Thread(target=opposite, args=(t2, 22)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        record(
            "X-C",
            "T1 locks22 then23; T2 locks23 then22",
            "One 40P01 victim and one commit",
            outcomes,
            sorted(r["result"] for r in outcomes) == ["40P01", "COMMITTED"]
            and not any(t.is_alive() for t in threads),
        )
        # 实际执行统一顺序重试，两会话均可完成。
        for c in [t1, t2]:
            c.execute(
                "SELECT parcel_id FROM parcel WHERE parcel_id IN (22,23) ORDER BY parcel_id FOR UPDATE"
            )
            c.commit()
        record(
            "X-C-RETRY",
            "Retry both complete transactions with ascending lock order",
            "Both committed",
            "Both committed",
        )
    finally:
        t1.close()
        t2.close()
    barrier = threading.Barrier(2)
    errors = []

    def append_audit() -> None:
        try:
            with psycopg.connect(dsn) as c:
                barrier.wait(timeout=5)
                c.execute(
                    "INSERT INTO security_audit_log(action,result,detail) VALUES ('LOGIN','FAILED','B concurrent append probe')"
                )
        except Exception as exc:
            errors.append(type(exc).__name__)

    threads = [threading.Thread(target=append_audit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    chain = fetch(observer, "SELECT bad_log_id,problem FROM verify_audit_chain()")
    record(
        "AUDIT-CONCURRENT",
        "Two concurrent audit INSERT transactions",
        "No errors, valid hash chain",
        dict(errors=errors, chain=chain),
        not errors and not chain and not any(t.is_alive() for t in threads),
    )


def main() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    db_name = "campus_parcel_b_verify_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    with connect(autocommit=True) as admin:
        admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(
                sql.Identifier(db_name)
            )
        )
        dsn = psycopg.conninfo.make_conninfo(
            os.environ.get("B_DATABASE_URL", os.environ.get("DATABASE_URL")),
            dbname=db_name,
        )
        server_version = admin.info.server_version
    # 专用验证库保留以便复核；不删除用户数据库，不在正式库做故障/篡改实验。
    (EVIDENCE / "environment.json").write_text(
        json.dumps(
            dict(
                database=db_name,
                version=server_version,
                timezone="Asia/Shanghai",
                source_commit="866f33b",
                scope="B database only",
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SET TIME ZONE 'Asia/Shanghai'")
        for name in ["00_schema.sql", "10_constraints.sql", "20_seed.sql"]:
            conn.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
        schema_and_data(conn)
        query_evidence(conn)
        plan_queries = [
            "SELECT parcel_id,arrived_at FROM parcel WHERE customer_id=1 ORDER BY arrived_at",
            "SELECT parcel_id FROM parcel WHERE status='WAITING' AND arrived_at<CURRENT_TIMESTAMP-INTERVAL '3 days'",
        ]
        conn.execute("ANALYZE parcel")
        plans_before = [
            fetch(conn, "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q)[0][0]
            for q in plan_queries
        ]
        for name in ["40_views_indexes.sql", "50_transactions.sql", "60_security.sql"]:
            conn.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
        plans_after = [
            fetch(conn, "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q)[0][0]
            for q in plan_queries
        ]
        (EVIDENCE / "index_plans.json").write_text(
            json.dumps(
                dict(queries=plan_queries, before=plans_before, after=plans_after),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        record(
            "INDEX-PLANS",
            "EXPLAIN ANALYZE before/after two query-specific indexes",
            "Both actual plans retained",
            dict(
                before=[p[0]["Plan"]["Node Type"] for p in plans_before],
                after=[p[0]["Plan"]["Node Type"] for p in plans_after],
            ),
        )
        integrity(conn)
        transactions(conn)
        views_and_seed_guard(conn)
        security(conn)
        concurrency(dsn, conn)
        # 安全可重入脚本只重新安装定义；不重新导入种子、不删除业务数据。
        before = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
        for name in [
            "00_schema.sql",
            "10_constraints.sql",
            "40_views_indexes.sql",
            "50_transactions.sql",
            "60_security.sql",
        ]:
            conn.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
        after = conn.execute("SELECT COUNT(*) FROM parcel").fetchone()[0]
        record(
            "RERUN",
            "Rerun non-destructive definition scripts",
            "Parcel count unchanged",
            (before, after),
            before == after == 160,
        )
        print(f"Validation database: {db_name}; {len(RECORDS)} recorded checks.")


if __name__ == "__main__":
    main()

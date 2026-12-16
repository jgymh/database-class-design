"""按本机环境密钥生成虚构种子数据；不打印口令、密钥或取件码。"""

import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from db_common import ROOT, load_env

REFERENCE_TIME = None


def literal(value: object) -> str:
    """序列化生成器内部的虚构值；运行时用户输入另用绑定参数。"""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        delta = int((value - REFERENCE_TIME).total_seconds())
        return f"(CURRENT_TIMESTAMP + INTERVAL '{delta} seconds')"
    return "'" + str(value).replace("'", "''") + "'"


def main() -> None:
    """生成同一事务时间基准下的虚构数据及对应事件。"""
    global REFERENCE_TIME
    load_env()
    hmac_key = bytes.fromhex(os.environ["PICKUP_CODE_HMAC_KEY"])
    aes_key = bytes.fromhex(os.environ["PICKUP_CODE_AES_KEY"])
    password = os.environ["SEED_PASSWORD"]
    if len(hmac_key) < 32 or len(aes_key) != 32 or len(password) < 16:
        raise ValueError("需要 32 字节十六进制密钥与至少 16 字符的测试口令")
    now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(microsecond=0)
    REFERENCE_TIME = now
    hasher = PasswordHasher()
    cipher = AESGCM(aes_key)
    lines = [
        "-- 20_seed.sql",
        "-- 用途：虚构测试数据；作者：B；依赖：00、10；顺序：20。",
        "-- 由 scripts/generate_seed.py 生成；密码摘要与密文不是密钥。",
        "-- C 联调时用本机 .env 重新生成；不要把演示密文当成生产数据。",
        "-- 仅空业务库可初始化；重复执行会明确拒绝，不会重置现有数据。",
        "BEGIN;",
        "SET SESSION TIME ZONE 'Asia/Shanghai';",
        "DO $$ BEGIN IF "
        + " OR ".join(
            f"EXISTS (SELECT 1 FROM {table})"
            for table in [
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
        )
        + " "
        "THEN RAISE EXCEPTION 'Seed requires empty business tables; use a fresh validation database'; "
        "END IF; END $$;",
    ]

    def insert(table: str, columns: list[str], rows: list[tuple]) -> None:
        """输出显式列清单；表与列均为生成器内的固定标识符。"""
        lines.append(
            f"INSERT INTO {table} (\n    " + ",\n    ".join(columns) + "\n) VALUES"
        )
        lines.append(
            ",\n".join(
                "    (" + ", ".join(literal(v) for v in row) + ")" for row in rows
            )
            + ";"
        )

    accounts = []
    for i in range(1, 45):
        role = "CUSTOMER" if i <= 40 else ("ADMIN" if i == 44 else "STAFF")
        username = f"test_customer_{i:02}" if i <= 40 else f"test_employee_{i-40:02}"
        accounts.append(
            (
                i,
                username,
                hasher.hash(password),
                "argon2id_v1",
                role,
                True,
                5 if i == 40 else 0,
                now + timedelta(minutes=10) if i == 40 else None,
            )
        )
    insert(
        "account",
        [
            "account_id",
            "username",
            "password_hash",
            "pwd_algo",
            "role",
            "is_active",
            "failed_attempts",
            "locked_until",
        ],
        accounts,
    )
    insert(
        "customer",
        ["customer_id", "account_id", "name", "phone", "customer_type"],
        [
            (
                i,
                i,
                f"测试用户{i:02}",
                f"1380000{i:04}",
                "STUDENT" if i <= 30 else "STAFF_MEMBER",
            )
            for i in range(1, 41)
        ],
    )
    insert(
        "student_customer",
        ["customer_id", "student_no", "major"],
        [(i, f"TEST-STUDENT-{i:03}", "测试专业") for i in range(1, 31)],
    )
    insert(
        "staff_customer",
        ["customer_id", "staff_no", "department"],
        [(i, f"TEST-STAFF-{i:03}", "测试部门") for i in range(31, 41)],
    )
    insert(
        "employee",
        ["employee_id", "account_id", "employee_no", "name", "phone"],
        [
            (i, i + 40, f"TEST-EMP-{i:03}", f"测试工作人员{i:02}", None)
            for i in range(1, 5)
        ],
    )
    insert(
        "courier_company",
        ["company_id", "company_name", "contact_phone"],
        [(i, f"测试快递公司{i}", None) for i in range(1, 5)],
    )
    insert(
        "storage_area",
        ["area_id", "area_name", "location_description"],
        [(i, f"{chr(64+i)}区", "虚构测试区域") for i in range(1, 4)],
    )
    slots = [
        (area, f"{n:02}", n != size)
        for area, size in [(1, 34), (2, 33), (3, 33)]
        for n in range(1, size + 1)
    ]
    insert("storage_slot", ["area_id", "slot_no", "is_enabled"], slots)
    enabled = [(a, n) for a, n, on in slots if on]
    parcels, pickups, events = [], [], []
    for i in range(1, 161):
        state = "WAITING" if i <= 70 else ("PICKED_UP" if i <= 145 else "RETURNED")
        customer = 1 if i <= 12 else 2 + ((i - 13) % 37)
        area, slot = enabled[(i - 1) % len(enabled)]
        company = 1 + ((i - 1) % 3)
        arrived = now - timedelta(
            days=(1 + (i % 8)) if i <= 70 else (35 + (i % 50)), hours=i % 12
        )
        # 随机测试码不写入 SQL/日志；HMAC 摘要与 AES-GCM 密文分开保存。
        code = str(100000 + int.from_bytes(os.urandom(4), "big") % 900000)
        digest = hmac.new(hmac_key, code.encode(), hashlib.sha256).hexdigest()
        # 六位空间小，防止当前待取码碰撞；历史码无需条件唯一。
        while state == "WAITING" and any(p[6] == digest for p in parcels[:70]):
            code = str(100000 + int.from_bytes(os.urandom(4), "big") % 900000)
            digest = hmac.new(hmac_key, code.encode(), hashlib.sha256).hexdigest()
        nonce = os.urandom(12)
        encrypted = (
            "v1:"
            + base64.urlsafe_b64encode(
                nonce + cipher.encrypt(nonce, code.encode(), None)
            ).decode()
        )
        employee = 1 + (i % 3)
        parcels.append(
            (
                i,
                company,
                f"TEST-PARCEL-{i:05}",
                customer,
                area,
                slot,
                digest,
                encrypted,
                state,
                arrived,
                employee,
            )
        )
        events.append(
            (
                len(events) + 1,
                i,
                "INBOUND",
                None,
                "WAITING",
                employee,
                arrived,
                "虚构入库事件",
            )
        )
        if state == "PICKED_UP":
            picked_at = arrived + timedelta(days=1, hours=i % 6)
            pickups.append((i - 70, i, employee, picked_at))
            events.append(
                (
                    len(events) + 1,
                    i,
                    "PICKUP",
                    "WAITING",
                    state,
                    employee,
                    picked_at,
                    "虚构取件事件",
                )
            )
        elif state == "RETURNED":
            events.append(
                (
                    len(events) + 1,
                    i,
                    "RETURN",
                    "WAITING",
                    state,
                    employee,
                    arrived + timedelta(days=7),
                    "虚构滞留退回",
                )
            )
    insert(
        "parcel",
        [
            "parcel_id",
            "company_id",
            "tracking_no",
            "customer_id",
            "area_id",
            "slot_no",
            "pickup_code_hash",
            "pickup_code_enc",
            "status",
            "arrived_at",
            "received_by",
        ],
        parcels,
    )
    insert(
        "pickup_record",
        ["pickup_id", "parcel_id", "handled_by", "picked_up_at"],
        pickups,
    )
    exceptions = []
    for i in range(1, 13):
        reported = now - timedelta(days=1, hours=i)
        resolved = i > 6
        exceptions.append(
            (
                i,
                i,
                ["DAMAGED", "INFO_ERROR", "MISPLACED", "OTHER"][(i - 1) % 4],
                "虚构异常场景",
                "RESOLVED" if resolved else "OPEN",
                1,
                reported,
                2 if resolved else None,
                reported + timedelta(hours=1) if resolved else None,
                "测试处理完成" if resolved else None,
            )
        )
        events.append(
            (
                len(events) + 1,
                i,
                "EXCEPTION_OPEN",
                "WAITING",
                "WAITING",
                1,
                reported,
                "虚构异常登记事件",
            )
        )
        if resolved:
            events.append(
                (
                    len(events) + 1,
                    i,
                    "EXCEPTION_RESOLVE",
                    "WAITING",
                    "WAITING",
                    2,
                    reported + timedelta(hours=1),
                    "虚构异常处理事件",
                )
            )
    insert(
        "exception_record",
        [
            "exception_id",
            "parcel_id",
            "exception_type",
            "description",
            "status",
            "reported_by",
            "reported_at",
            "resolved_by",
            "resolved_at",
            "resolution",
        ],
        exceptions,
    )
    insert(
        "parcel_event",
        [
            "event_id",
            "parcel_id",
            "event_type",
            "before_status",
            "after_status",
            "operated_by",
            "occurred_at",
            "remark",
        ],
        events,
    )
    login_rows = []
    for i in range(1, 21):
        result = (
            "FAIL_PASSWORD" if i <= 8 else ("FAIL_LOCKED" if i <= 10 else "SUCCESS")
        )
        login_rows.append(
            (
                i,
                i,
                f"test_customer_{i:02}",
                now - timedelta(hours=i),
                "127.0.0.1",
                "B synthetic fixture",
                result,
                "虚构登录样例",
            )
        )
    insert(
        "login_attempt",
        [
            "attempt_id",
            "account_id",
            "username_attempted",
            "attempted_at",
            "ip_address",
            "user_agent",
            "result",
            "reason",
        ],
        login_rows,
    )
    audit_rows = []
    for i in range(1, 41):
        if i <= 8:
            action, result = "PERMISSION_DENIED", "DENIED"
        elif i <= 18:
            action, result = "PICKUP_VERIFY_FAIL", "FAILED"
        elif i <= 28:
            action, result = "LOGIN", "FAILED"
        elif i <= 34:
            action, result = "LOGIN", "SUCCESS"
        else:
            action, result = "PICKUP", "SUCCESS"
        target_type = "ACCOUNT" if action == "LOGIN" else "PARCEL"
        target_id = (
            i if action == "LOGIN" else (71 + (i - 35) if action == "PICKUP" else i)
        )
        occurred_at = now - timedelta(hours=41 - i)
        actor = 41
        if action == "LOGIN":
            attempt = login_rows[i - 19]
            # i=19..28 对应失败尝试1..10；i=29..34对应成功尝试11..16。
            target_id, actor, occurred_at = attempt[1], attempt[1], attempt[3]
        elif action == "PICKUP":
            pickup = pickups[i - 35]
            actor, occurred_at = pickup[2] + 40, pickup[3]
        audit_rows.append(
            (
                occurred_at,
                actor,
                action,
                target_type,
                target_id,
                result,
                "127.0.0.1",
                "虚构安全事件，不代表实际攻击测试",
            )
        )
    insert(
        "security_audit_log",
        [
            "occurred_at",
            "actor_account_id",
            "action",
            "target_type",
            "target_id",
            "result",
            "ip_address",
            "detail",
        ],
        audit_rows,
    )
    for table in [
        "account",
        "customer",
        "employee",
        "courier_company",
        "storage_area",
        "parcel",
        "pickup_record",
        "exception_record",
        "parcel_event",
        "login_attempt",
    ]:
        column = {
            "storage_area": "area_id",
            "courier_company": "company_id",
            "parcel_event": "event_id",
            "login_attempt": "attempt_id",
            "exception_record": "exception_id",
            "pickup_record": "pickup_id",
        }.get(table, table + "_id")
        lines.append(
            f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), (SELECT max({column}) FROM {table}));"
        )
    lines += ["COMMIT;", ""]
    (ROOT / "sql/20_seed.sql").write_text(
        "\n".join(lines), encoding="utf-8", newline="\n"
    )
    print(
        "Generated synthetic seed SQL: 44 accounts, 40 customers, 160 parcels; secrets not printed."
    )


if __name__ == "__main__":
    main()

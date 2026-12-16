"""依据 A 的数据字典和冻结契约检查实际 MySQL 8 对象。"""

import re

import psycopg

from db_common import ROOT


def dictionary_tables() -> dict:
    """读取字段定义、主键、唯一键和外键，不另建一份字段类型清单。"""
    text = (ROOT / "docs/04_数据字典.md").read_text(encoding="utf-8-sig")
    tables = {}
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        heading = re.match(r"\d+\. `([a-z_]+)`", block)
        if not heading:
            continue
        columns = []
        for line in block.splitlines():
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) >= 5 and re.fullmatch(r"`[a-z_]+`", cells[0]):
                columns.append(
                    dict(
                        name=cells[0].strip("`"),
                        type=cells[1],
                        not_null=cells[2] != "是",
                        flags=cells[3],
                    )
                )
        tables[heading[1]] = dict(columns=columns, source=block)
    if len(tables) != 14:
        raise ValueError("数据字典表数量已变化，请先核对冻结契约")
    return tables


def normalized_type(type_name: str) -> str:
    """把 MySQL 8 类型别名转为数据字典的表示。"""
    return (
        type_name.replace("character varying", "VARCHAR")
        .replace("character", "CHAR")
        .replace("timestamp with time zone", "DATETIME(6)")
        .upper()
    )


def assert_schema(conn: psycopg.Connection, *, indexes: bool = True) -> dict:
    """检查字段、键、删除策略、枚举及三类生成列 + 唯一索引；漂移时停止。"""
    tables = dictionary_tables()
    issues = []
    constraints = conn.execute(
        """SELECT c.relname, k.contype,
        ARRAY(SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY AS x(num,ord)
            JOIN pg_attribute AS a ON a.attrelid=k.conrelid AND a.attnum=x.num ORDER BY x.ord),
        rc.relname,
        ARRAY(SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY AS x(num,ord)
            JOIN pg_attribute AS a ON a.attrelid=k.confrelid AND a.attnum=x.num ORDER BY x.ord),
        k.confdeltype, pg_get_constraintdef(k.oid)
        FROM pg_constraint AS k JOIN pg_class AS c ON c.oid=k.conrelid
        JOIN pg_namespace AS n ON n.oid=c.relnamespace
        LEFT JOIN pg_class AS rc ON rc.oid=k.confrelid
        WHERE n.nspname='public'"""
    ).fetchall()
    column_count = 0
    for table, spec in tables.items():
        expected = [(c["name"], c["type"], c["not_null"]) for c in spec["columns"]]
        actual = conn.execute(
            """SELECT a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull
            FROM pg_attribute AS a JOIN pg_class AS c ON c.oid=a.attrelid
            JOIN pg_namespace AS n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND c.relname=%s AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY a.attnum""",
            (table,),
        ).fetchall()
        actual = [(name, normalized_type(typ), nn) for name, typ, nn in actual]
        column_count += len(actual)
        if actual != expected:
            issues.append(f"{table}: 字段顺序、类型或可空性与字典不一致")
        own = [r for r in constraints if r[0] == table]
        primary = [c["name"] for c in spec["columns"] if "PK" in c["flags"]]
        if not any(r[1] == "p" and r[2] == primary for r in own):
            issues.append(f"{table}: 主键与字典不一致")
        for column in spec["columns"]:
            name, flags = column["name"], column["flags"]
            if "UQ" in flags and not any(r[1] == "u" and r[2] == [name] for r in own):
                issues.append(f"{table}.{name}: 缺少唯一约束")
            parent_match = re.search(r"FK→`?([a-z_]+)", flags)
            if parent_match:
                parent = parent_match[1]
                target = [
                    c["name"] for c in tables[parent]["columns"] if "PK" in c["flags"]
                ]
                if not any(
                    r[1] == "f"
                    and r[2] == [name]
                    and r[3] == parent
                    and r[4] == target
                    and r[5] == "r"
                    for r in own
                ):
                    issues.append(f"{table}.{name}: 外键或 RESTRICT 删除策略不一致")
        for match in re.finditer(
            r"FK\(([^)]+)\)\s*→\s*([a-z_]+)\(([^)]+)\)", spec["source"]
        ):
            keys = [v.strip() for v in match[1].split(",")]
            target = [v.strip() for v in match[3].split(",")]
            if not any(
                r[1] == "f"
                and r[2] == keys
                and r[3] == match[2]
                and r[4] == target
                and r[5] == "r"
                for r in own
            ):
                issues.append(f"{table}: 复合外键或删除策略不一致")
        for match in re.finditer(r"UQ\(([^)]+)\)", spec["source"]):
            keys = [v.strip() for v in match[1].split(",")]
            if not any(r[1] == "u" and r[2] == keys for r in own):
                issues.append(f"{table}: 复合唯一约束与字典不一致")
    enum_columns = {
        "包裹状态": [
            ("parcel", "status"),
            ("parcel_event", "before_status"),
            ("parcel_event", "after_status"),
        ],
        "异常状态": [("exception_record", "status")],
        "账号角色": [("account", "role")],
        "登录结果": [("login_attempt", "result")],
        "用户类型": [("customer", "customer_type")],
        "异常类型": [("exception_record", "exception_type")],
        "包裹事件类型": [("parcel_event", "event_type")],
        "审计动作": [("security_audit_log", "action")],
        "审计结果": [("security_audit_log", "result")],
        "审计目标类型": [("security_audit_log", "target_type")],
    }
    enum_checks = 0
    for line in (
        (ROOT / "docs/contract.md").read_text(encoding="utf-8-sig").splitlines()
    ):
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        for label, targets in enum_columns.items():
            if cells[0] != label and not cells[0].startswith(label + " "):
                continue
            # 管道符也出现在枚举值中，因此读取除首列外的整行。
            values = set(re.findall(r"`([A-Z][A-Z_]+)`", "|".join(cells[1:])))
            for table, column in targets:
                enum_checks += 1
                if not any(
                    r[0] == table
                    and r[1] == "c"
                    and r[2] == [column]
                    and set(re.findall(r"'([^']+)'", r[6])) == values
                    for r in constraints
                ):
                    issues.append(f"{table}.{column}: CHECK 枚举与冻结契约不一致")
    if enum_checks != 12:
        issues.append("枚举契约行识别不完整")
    if indexes:
        actual_indexes = conn.execute(
            """SELECT c.relname,i.indisunique,
            ARRAY(SELECT a.attname FROM unnest(i.indkey) WITH ORDINALITY AS x(num,ord)
                JOIN pg_attribute AS a ON a.attrelid=i.indrelid AND a.attnum=x.num ORDER BY x.ord),
            pg_get_expr(i.indpred,i.indrelid)
            FROM pg_index AS i JOIN pg_class AS c ON c.oid=i.indexrelid
            JOIN pg_namespace AS n ON n.oid=c.relnamespace WHERE n.nspname='public'"""
        ).fetchall()
        for name, keys, value in [
            ("uq_waiting_pickup_code", ["pickup_code_hash"], "WAITING"),
            ("uq_waiting_slot", ["area_id", "slot_no"], "WAITING"),
            ("uq_open_exception", ["parcel_id"], "OPEN"),
        ]:
            if not any(
                r[0] == name
                and r[1]
                and r[2] == keys
                and r[3]
                and set(re.findall(r"'([^']+)'", r[3])) == {value}
                for r in actual_indexes
            ):
                issues.append(f"{name}: 生成列 + 唯一索引不符合字典")
    if issues:
        raise ValueError("数据库与冻结资料不一致：" + "；".join(issues))
    return dict(
        tables=len(tables), columns=column_count, enum_checks=enum_checks, issues=[]
    )

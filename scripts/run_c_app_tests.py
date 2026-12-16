"""C 应用端验收：在全新测试库上执行 20 项应用测试并生成测试记录与脱敏日志。

用法（仓库根目录）：
    .venv/Scripts/python -m scripts.run_c_app_tests
    .venv/Scripts/python scripts/run_c_app_tests.py

流程：
1. 用本地 .env 的管理员连接重建独立测试库（默认 campus_parcel_c_apptest）；
2. 生成种子 SQL（scripts/generate_seed.py，结束后恢复仓库内 sql/20_seed.sql）、
   部署 B 部分 SQL（scripts/run_b.py）与应用最小权限角色（scripts/setup_app_roles.py）；
3. 通过 Flask 应用真实路由 + 真实 MySQL 8.0 执行 20 项应用用例，逐项记录请求/响应/数据库核对；
4. 输出 assets/c_evidence/应用测试记录.md、app_test_records.json 与 logs/<用例编号>.json。

日志脱敏：口令、CSRF 令牌与正确取件码不写入证据文件；不记录会话 Cookie 与密钥。
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import pymysql
from pymysql.cursors import DictCursor

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import create_app  # noqa: E402
from backend.config import Settings, load_env  # noqa: E402
from backend.services import crypto  # noqa: E402

SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from db_common import connect as db_connect  # noqa: E402
from db_common import parse_url  # noqa: E402

TZ = ZoneInfo("Asia/Shanghai")
TESTER = "C（杨）"
NEW_PASSWORD = "TestPass#2026"
ADMIN_USER = "test_employee_04"
STAFF_USER = "test_employee_01"
CUSTOMER_USER = "test_customer_01"

FORBIDDEN_RESPONSE_KEYS = {"password_hash", "pickup_code_hash", "pickup_code_enc", "pwd_algo"}
PHONE_FULL_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
CASE_ORDER = [
    "F-01", "F-02", "F-03", "F-04", "F-05", "F-06", "F-07", "F-08", "F-09", "F-10",
    "T-03", "P-01", "P-02", "P-03", "P-04", "S1", "S2", "S3", "S4", "S7",
]
BOOLEAN_KEYS = {
    "is_active", "is_enabled", "is_locked", "is_occupied", "argon2",
    "has_open", "has_resolved_at", "has_open_exception", "has_open_exception",
}


def now_iso(moment: datetime | None = None) -> str:
    return (moment or datetime.now(TZ)).isoformat(timespec="seconds")


def jsonable(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: jsonable(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((jsonable(item) for item in value), key=lambda item: str(item))
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value


def short(value, limit: int = 180) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(jsonable(value), ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def sanitize(value, *, response: bool, secret_codes: set[str]):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "password":
                result[key] = "***"
            elif key == "csrf_token" and response:
                result[key] = "***"
            elif key == "pickup_code" and response and item is not None:
                result[key] = "<取件码，已脱敏>"
            elif (
                key == "pickup_code"
                and isinstance(item, str)
                and item in secret_codes
            ):
                result[key] = "<正确取件码，已脱敏>"
            else:
                result[key] = sanitize(item, response=response, secret_codes=secret_codes)
        return result
    if isinstance(value, list):
        return [sanitize(item, response=response, secret_codes=secret_codes) for item in value]
    return value


def md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


class Result:
    """一次 HTTP 调用的结果封装。"""

    def __init__(self, resp, body):
        self.resp = resp
        self.status = resp.status_code
        self.body = body
        self.code = body.get("code") if isinstance(body, dict) else None
        self.message = body.get("message") if isinstance(body, dict) else None
        self.data = body.get("data") if isinstance(body, dict) else None


class Client:
    """带 CSRF 令牌的 Flask 测试客户端。"""

    def __init__(self, app, label: str):
        self.label = label
        self.raw = app.test_client()
        self.csrf: str | None = None


class Case:
    """单个用例的记录器：步骤、数据库核对与断言。"""

    def __init__(self, rec: "Recorder", case_id: str, title: str, input_text: str, expected_text: str):
        self.rec = rec
        self.case_id = case_id
        self.title = title
        self.input_text = input_text
        self.expected_text = expected_text
        self.started_at = now_iso()
        self.finished_at: str | None = None
        self.steps: list[dict] = []
        self.assertions: list[dict] = []
        self.summary_parts: list[str] = []
        self.conclusion = "未执行"

    def req(self, client: Client, name: str, method: str, path: str, *,
            body: dict | None = None, params: dict | None = None,
            csrf: bool = True) -> Result:
        return self.rec.do(self, client, name, method, path, body=body, params=params, csrf=csrf)

    def db(self, name: str, query: str, params: tuple = ()) -> list[dict]:
        rows = self.rec.query(query, params)
        self.steps.append({
            "name": name,
            "sql": " ".join(query.split()),
            "params": jsonable(list(params)),
            "result": rows,
        })
        return rows

    def note(self, name: str, text: str) -> None:
        self.steps.append({"name": name, "note": text})

    def check(self, name: str, expected, actual, *, key: bool = False,
              passed: bool | None = None, summary: str | None = None) -> bool:
        if passed is None:
            passed = expected == actual
        self.assertions.append({
            "name": name,
            "expected": jsonable(expected),
            "actual": jsonable(actual),
            "passed": bool(passed),
        })
        if key:
            self.summary_parts.append(summary or f"{name}：{short(actual)}")
        return bool(passed)

    def finish(self) -> None:
        self.finished_at = now_iso()
        all_ok = bool(self.assertions) and all(item["passed"] for item in self.assertions)
        self.conclusion = "通过" if all_ok else "未通过"

    def to_dict(self) -> dict:
        passed = sum(1 for item in self.assertions if item["passed"])
        return {
            "case_id": self.case_id,
            "title": self.title,
            "conclusion": self.conclusion,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "input": self.input_text,
            "expected": self.expected_text,
            "actual": "；".join(self.summary_parts),
            "checks_total": len(self.assertions),
            "checks_passed": passed,
            "evidence_log": f"logs/{self.case_id}.json",
            "steps": self.steps,
            "assertions": self.assertions,
        }


class Recorder:
    """全局记录器：管理数据库连接、脱敏响应缓存与输出文件。"""

    def __init__(self, *, run_id: str, db_name: str, admin_conn, query_dsn: str,
                 app_dsn: str, aes_key: bytes, output_dir: Path):
        self.run_id = run_id
        self.db_name = db_name
        self.admin_conn = admin_conn
        self.query_dsn = query_dsn
        self.app_dsn = app_dsn
        self.aes_key = aes_key
        self.output_dir = output_dir
        self.secret_codes: set[str] = set()
        self.cases: list[Case] = []
        self.responses: list[dict] = []
        self.meta: dict = {}

    def query(self, query: str, params: tuple = ()) -> list[dict]:
        with self.admin_conn.cursor() as cur:
            cur.execute(query, params if params else None)
            rows = cur.fetchall() if cur.description else []
        result = []
        for row in rows:
            item = jsonable(dict(row))
            for key in BOOLEAN_KEYS & item.keys():
                if item[key] is not None:
                    item[key] = bool(item[key])
            result.append(item)
        return result

    def do(self, case: Case, client: Client, name: str, method: str, path: str, *,
           body: dict | None = None, params: dict | None = None, csrf: bool = True) -> Result:
        url = path
        if params:
            clean = {key: value for key, value in params.items() if value is not None}
            if clean:
                url = f"{url}?{urlencode(clean)}"
        headers = {}
        if csrf and method.upper() not in ("GET", "HEAD", "OPTIONS") and client.csrf:
            headers["X-CSRF-Token"] = client.csrf
        resp = client.raw.open(
            url, method=method.upper(), json=body if body is not None else None, headers=headers
        )
        payload = resp.get_json(silent=True)
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            token = payload["data"].get("csrf_token")
            if isinstance(token, str):
                client.csrf = token
        self.responses.append({
            "case": case.case_id,
            "method": method.upper(),
            "path": path,
            "status": resp.status_code,
            "body": payload,
        })
        entry = {
            "name": name,
            "client": client.label,
            "at": now_iso(),
            "request": {
                "method": method.upper(),
                "path": url,
                "body": sanitize(body, response=False, secret_codes=self.secret_codes)
                if body is not None else None,
            },
            "response": {"status": resp.status_code, "body": sanitize(
                payload, response=True, secret_codes=self.secret_codes
            ) if payload is not None else None},
        }
        if payload is None:
            entry["response"]["content_type"] = resp.content_type
        case.steps.append(entry)
        return Result(resp, payload)

    def start(self, case_id: str, title: str, input_text: str, expected_text: str) -> Case:
        case = Case(self, case_id, title, input_text, expected_text)
        self.cases.append(case)
        return case

    def find(self, case_id: str) -> Case:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise KeyError(case_id)

    def decrypt_code(self, parcel_id: int) -> str:
        row = self.query(
            "SELECT pickup_code_enc FROM parcel WHERE parcel_id = %s", (parcel_id,)
        )[0]
        code = crypto.decrypt_pickup_code(row["pickup_code_enc"], self.aes_key)
        self.secret_codes.add(code)
        return code


# ---------- 数据库准备 ----------


def url_with_db(dsn: str, db_name: str) -> str:
    """替换 MySQL 连接串中的库名，保留账号、口令与主机端口。"""
    if not re.fullmatch(r"[A-Za-z0-9_]+", db_name):
        raise ValueError("测试库名只允许字母、数字与下划线")
    cfg = parse_url(dsn)
    return (
        f"mysql://{quote(cfg['user'], safe='')}:{quote(cfg['password'], safe='')}"
        f"@{cfg['host']}:{cfg['port']}/{db_name}"
    )


def build_test_database(db_name: str, admin_dsn: str, app_dsn: str) -> tuple[str, str, list[str]]:
    """重建 MySQL 测试库并执行种子生成、SQL 部署与应用账号授权脚本。"""
    admin_cfg = parse_url(admin_dsn)
    test_admin_dsn = url_with_db(admin_dsn, db_name)
    test_app_dsn = url_with_db(app_dsn, db_name)
    conn = pymysql.connect(
        host=admin_cfg["host"],
        port=admin_cfg["port"],
        user=admin_cfg["user"],
        password=admin_cfg["password"],
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        cur = conn.cursor()
        cur.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
        cur.execute(
            f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    finally:
        conn.close()
    seed_path = ROOT / "sql" / "20_seed.sql"
    original_seed = seed_path.read_bytes()
    logs: list[str] = []
    child_env = os.environ.copy()
    child_env["B_DATABASE_URL"] = test_admin_dsn
    child_env["DATABASE_URL"] = test_app_dsn
    try:
        for script in ("generate_seed.py", "run_b.py", "setup_app_roles.py"):
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / script)],
                cwd=str(ROOT), env=child_env, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            logs.append(f"$ python scripts/{script}\n{output.strip()}")
            print(f"[db] {script} exit={proc.returncode}")
            if proc.returncode != 0:
                raise RuntimeError(f"{script} 执行失败：\n{output}")
    finally:
        seed_path.write_bytes(original_seed)
    return test_admin_dsn, test_app_dsn, logs


# ---------- 用例公共查询 ----------


def pick_waiting_parcel(rec: Recorder, used: set[int]) -> int:
    """选择种子中无异常历史、无取件核验失败日志的干净待取包裹，避免种子样例日志干扰计数。"""
    rows = rec.query(
        """SELECT p.parcel_id FROM parcel AS p
           WHERE p.status = 'WAITING'
             AND NOT EXISTS (
                 SELECT 1 FROM exception_record AS e WHERE e.parcel_id = p.parcel_id
             )
             AND NOT EXISTS (
                 SELECT 1 FROM security_audit_log AS l
                 WHERE l.action = 'PICKUP_VERIFY_FAIL' AND l.target_type = 'PARCEL'
                   AND l.target_id = p.parcel_id
             )
           ORDER BY p.parcel_id"""
    )
    for row in rows:
        if row["parcel_id"] not in used:
            used.add(row["parcel_id"])
            return int(row["parcel_id"])
    raise RuntimeError("测试库中没有可用的待取包裹")


def parcel_slot(rec: Recorder, parcel_id: int) -> tuple[int, str]:
    row = rec.query(
        "SELECT area_id, slot_no FROM parcel WHERE parcel_id = %s", (parcel_id,)
    )[0]
    return int(row["area_id"]), row["slot_no"]


def slot_waiting_count(rec: Recorder, area_id: int, slot_no: str) -> int:
    row = rec.query(
        """SELECT COUNT(*) AS n FROM parcel
           WHERE area_id = %s AND slot_no = %s AND status = 'WAITING'""",
        (area_id, slot_no),
    )[0]
    return int(row["n"])


def audit_rows(rec: Recorder, where: str, params: tuple = (), limit: int = 10) -> list[dict]:
    return rec.query(
        f"""SELECT log_id, action, result, actor_account_id, target_type, target_id, detail
            FROM security_audit_log WHERE {where} ORDER BY log_id DESC LIMIT {int(limit)}""",
        params,
    )


def wrong_code(actual: str) -> str:
    return "000000" if actual != "000000" else "000001"


# ---------- 主流程 ----------


def run_cases(rec: Recorder, app, *, seed_password: str, db_logs: list[str]) -> dict:
    admin = Client(app, "管理员")
    staff = Client(app, "工作人员")
    customer = Client(app, "客户甲")
    anon = Client(app, "未登录访客")
    used_parcels: set[int] = set()
    ts = datetime.now(TZ).strftime("%m%d%H%M%S")
    state: dict = {}

    # ---------------- F-01 三类角色登录 ----------------
    c = rec.start(
        "F-01", "三类角色登录进入对应页面",
        "管理员 test_employee_04、工作人员 test_employee_01、用户 test_customer_01 分别调用 "
        "POST /api/auth/login 与 /api/auth/me；访问页面入口 /、/staff.html、/customer.html；"
        "客户访问 /api/me/parcels 与工作人员接口 /api/parcels；客户退出后再次调用 /api/auth/me。",
        "三种角色均登录成功并返回各自角色与页面身份；管理员/工作人员可用工作人员接口，"
        "用户仅可用本人包裹接口（访问工作人员接口返回 403）；退出后会话失效返回 401。",
    )
    r = c.req(anon, "打开登录页入口 /", "GET", "/")
    c.check("页面入口 / 返回 200 且为 text/html", True,
            r.status == 200 and "text/html" in r.resp.content_type, key=True)
    r = c.req(anon, "打开工作人员页面入口 /staff.html", "GET", "/staff.html")
    c.check("页面入口 /staff.html 返回 200", True,
            r.status == 200 and "text/html" in r.resp.content_type, key=True)
    r = c.req(anon, "打开用户页面入口 /customer.html", "GET", "/customer.html")
    c.check("页面入口 /customer.html 返回 200", True,
            r.status == 200 and "text/html" in r.resp.content_type, key=True)

    roles = {}
    for client, username, expected_role in (
        (admin, ADMIN_USER, "ADMIN"),
        (staff, STAFF_USER, "STAFF"),
        (customer, CUSTOMER_USER, "CUSTOMER"),
    ):
        r = c.req(client, f"{client.label} {username} 登录", "POST", "/api/auth/login",
                  body={"username": username, "password": seed_password}, csrf=False)
        roles[expected_role] = r.data.get("role") if r.data else None
        c.check(f"{username} 登录成功并返回角色 {expected_role}", True,
                r.status == 200 and r.code == 0 and roles[expected_role] == expected_role)
        r_me = c.req(client, f"{client.label} 读取 /api/auth/me", "GET", "/api/auth/me")
        c.check(f"{client.label} /api/auth/me 与登录角色一致", expected_role,
                r_me.data.get("role") if r_me.data else None)
        client.csrf = (r_me.data or {}).get("csrf_token") or client.csrf
    c.check("三类角色登录结果", ["ADMIN", "STAFF", "CUSTOMER"],
            [roles.get("ADMIN"), roles.get("STAFF"), roles.get("CUSTOMER")], key=True)

    r = c.req(staff, "工作人员查询包裹列表 /api/parcels", "GET", "/api/parcels",
              params={"limit": 1})
    c.check("工作人员可访问 /api/parcels", 200, r.status)
    r = c.req(customer, "客户访问工作人员接口 /api/parcels", "GET", "/api/parcels")
    c.check("客户访问工作人员接口被拒 403", 403, r.status, key=True)
    r = c.req(customer, "客户访问本人包裹 /api/me/parcels", "GET", "/api/me/parcels")
    c.check("客户可访问 /api/me/parcels", 200, r.status, key=True)
    c.note("前端跳转规则", "frontend/static/js/login.js 的 targetFor(role)：CUSTOMER → /customer.html，"
           "其余（STAFF/ADMIN）→ /staff.html；登录成功后按登录返回的 role 跳转。")

    out_client = Client(app, "退出验证客户端")
    r = c.req(out_client, "额外客户端登录客户账号", "POST", "/api/auth/login",
              body={"username": CUSTOMER_USER, "password": seed_password}, csrf=False)
    out_client.csrf = (r.data or {}).get("csrf_token")
    r = c.req(out_client, "客户退出登录", "POST", "/api/auth/logout")
    c.check("退出登录成功", 200, r.status)
    r = c.req(out_client, "退出后访问 /api/auth/me", "GET", "/api/auth/me")
    c.check("退出后会话失效返回 401", 401, r.status, key=True)
    c_dat = rec.query(
        "SELECT account_id FROM account WHERE username = %s", (CUSTOMER_USER,)
    )[0]
    rows = audit_rows(rec, "action = 'LOGOUT' AND actor_account_id = %s", (c_dat["account_id"],))
    c.check("退出写入 LOGOUT 审计", True, len(rows) >= 1, key=True)
    c.finish()

    # ---------------- F-02 创建学生 / 教职工用户 ----------------
    c = rec.start(
        "F-02", "创建学生 / 教职工用户（父子类同事务与唯一性）",
        f"管理员 POST /api/admin/customers：学生 c_stu_{ts}（学号 CS{ts}，专业 计算机科学与技术）、"
        f"教职工 c_emp_{ts}（工号 ES{ts}，部门 后勤保障处），口令为测试口令；再以新用户名重复学号 "
        f"CS{ts}、以重复用户名 c_stu_{ts} 重复注册；最后用新学生账号登录。",
        "学生与教职工的账号、customer 及对应子类（student_customer / staff_customer）在同一事务写入；"
        "重复学号/用户名被 409 拒绝且无残留账号或子类记录；新学生账号可正常登录。",
    )
    student_username = f"c_stu_{ts}"
    staff_customer_username = f"c_emp_{ts}"
    r = c.req(admin, "创建学生用户", "POST", "/api/admin/customers", body={
        "username": student_username, "password": NEW_PASSWORD, "name": "应用测试学生",
        "phone": "13912345678", "customer_type": "STUDENT",
        "student_no": f"CS{ts}", "major": "计算机科学与技术",
    })
    c.check("创建学生用户成功", True,
            r.status == 200 and r.code == 0 and r.data.get("customer_type") == "STUDENT",
            key=True, summary=f"HTTP {r.status}，customer_id={((r.data or {}).get('customer_id'))}")
    state["student_account_id"] = r.data.get("account_id")
    state["student_customer_id"] = r.data.get("customer_id")
    state["student_username"] = student_username
    c.check("响应手机号已脱敏", "139****5678", r.data.get("masked_phone"))
    rows = c.db(
        "核对学生：账号、customer、student_customer 一致",
        """SELECT a.role, a.is_active, a.pwd_algo, (a.password_hash LIKE '$argon2id$%%') AS argon2,
                  cu.customer_type, su.student_no, su.major,
                  (SELECT COUNT(*) FROM staff_customer AS sc WHERE sc.customer_id = cu.customer_id)
                      AS staff_subtype_rows
           FROM account AS a
           JOIN customer AS cu ON cu.account_id = a.account_id
           JOIN student_customer AS su ON su.customer_id = cu.customer_id
           WHERE a.username = %s""", (student_username,),
    )
    c.check("学生账号/用户/学生子类同一事务写入且无多余子类", True,
            len(rows) == 1 and rows[0]["role"] == "CUSTOMER" and rows[0]["is_active"] is True
            and rows[0]["pwd_algo"] == "argon2id_v1" and rows[0]["argon2"] is True
            and rows[0]["customer_type"] == "STUDENT" and rows[0]["student_no"] == f"CS{ts}"
            and rows[0]["major"] == "计算机科学与技术" and rows[0]["staff_subtype_rows"] == 0,
            key=True, summary="account(role=CUSTOMER, argon2id_v1)+customer(STUDENT)+student_customer 一致")

    r = c.req(admin, "创建教职工用户", "POST", "/api/admin/customers", body={
        "username": staff_customer_username, "password": NEW_PASSWORD, "name": "应用测试教职工",
        "phone": "13812345678", "customer_type": "STAFF_MEMBER",
        "staff_no": f"ES{ts}", "department": "后勤保障处",
    })
    c.check("创建教职工用户成功", True,
            r.status == 200 and r.code == 0 and r.data.get("customer_type") == "STAFF_MEMBER",
            key=True, summary=f"HTTP {r.status}，customer_id={((r.data or {}).get('customer_id'))}")
    rows = c.db(
        "核对教职工：账号、customer、staff_customer 一致",
        """SELECT a.role, cu.customer_type, sc.staff_no, sc.department,
                  (SELECT COUNT(*) FROM student_customer AS su WHERE su.customer_id = cu.customer_id)
                      AS student_subtype_rows
           FROM account AS a
           JOIN customer AS cu ON cu.account_id = a.account_id
           JOIN staff_customer AS sc ON sc.customer_id = cu.customer_id
           WHERE a.username = %s""", (staff_customer_username,),
    )
    c.check("教职工账号/用户/教职工子类一致", True,
            len(rows) == 1 and rows[0]["role"] == "CUSTOMER"
            and rows[0]["customer_type"] == "STAFF_MEMBER" and rows[0]["staff_no"] == f"ES{ts}"
            and rows[0]["department"] == "后勤保障处" and rows[0]["student_subtype_rows"] == 0,
            key=True, summary="account(CUSTOMER)+customer(STAFF_MEMBER)+staff_customer 一致")

    dup_username = f"c_stu2_{ts}"
    r = c.req(admin, "新用户名 + 重复学号创建学生", "POST", "/api/admin/customers", body={
        "username": dup_username, "password": NEW_PASSWORD, "name": "重复学号测试",
        "phone": "13912340001", "customer_type": "STUDENT",
        "student_no": f"CS{ts}", "major": "软件工程",
    })
    c.check("重复学号被拒绝 409", 409, r.status)
    c.check("重复学号提示", "学号已存在", r.message)
    rows = c.db(
        "核对重复学号失败后无残留",
        """SELECT
               (SELECT COUNT(*) FROM account WHERE username = %s) AS account_rows,
               (SELECT COUNT(*) FROM customer AS cu JOIN account AS a ON a.account_id = cu.account_id
                 WHERE a.username = %s) AS customer_rows,
               (SELECT COUNT(*) FROM student_customer WHERE student_no = %s) AS student_rows""",
        (dup_username, dup_username, f"CS{ts}"),
    )
    c.check("重复学号事务回滚无残留账号/用户/子类", {"account_rows": 0, "customer_rows": 0, "student_rows": 1},
            rows[0], key=True, summary="account=0、customer=0、student_customer 仅原 1 条")

    r = c.req(admin, "重复用户名创建学生", "POST", "/api/admin/customers", body={
        "username": student_username, "password": NEW_PASSWORD, "name": "重复用户名测试",
        "phone": "13912340002", "customer_type": "STUDENT",
        "student_no": f"CS2{ts}", "major": "软件工程",
    })
    c.check("重复用户名被拒绝 409", 409, r.status, key=True)
    c.check("重复用户名提示", "用户名已存在", r.message)
    rows = c.db(
        "核对重复用户名失败后无残留子类",
        """SELECT
               (SELECT COUNT(*) FROM account WHERE username = %s) AS account_rows,
               (SELECT COUNT(*) FROM student_customer WHERE student_no = %s) AS student_rows""",
        (student_username, f"CS2{ts}"),
    )
    c.check("重复用户名事务回滚无残留子类", {"account_rows": 1, "student_rows": 0}, rows[0])

    student_client = Client(app, "新学生账号")
    r = c.req(student_client, "新学生账号登录", "POST", "/api/auth/login",
              body={"username": student_username, "password": NEW_PASSWORD}, csrf=False)
    c.check("新学生账号登录成功且绑定同一 customer_id", True,
            r.status == 200 and r.data.get("role") == "CUSTOMER"
            and r.data.get("customer_id") == state["student_customer_id"],
            key=True, summary=f"HTTP {r.status}，role=CUSTOMER，customer_id={((r.data or {}).get('customer_id'))}")
    student_client.csrf = (r.data or {}).get("csrf_token")
    state["student_client"] = student_client
    c.finish()

    # ---------------- F-03 包裹入库并分配货位 ----------------
    c = rec.start(
        "F-03", "包裹入库并分配货位",
        f"工作人员 GET /api/reference/options 选取区域 3 的空闲启用货位，再 POST /api/parcels 入库 "
        f"（company_id=1, customer_id=1, tracking_no=C-APP-{ts}）；核对返回的取件码与库中 AES-GCM 密文、"
        "HMAC 摘要；再以相同 (company_id, tracking_no) 重复入库，并向已占用货位入库。",
        "入库成功并返回 6 位取件码（仅本次明文），状态 WAITING；密文解密与 HMAC 核验一致，"
        "生成 INBOUND 事件；货位占用；重复运单与重复货位均被 409 拒绝。",
    )
    r_opts = c.req(staff, "工作人员读取下拉选项 /api/reference/options", "GET",
                   "/api/reference/options")
    c.check("读取下拉选项成功", 200, r_opts.status)
    slots = (r_opts.data or {}).get("slots", [])
    free_slot = next(
        (s["slot_no"] for s in slots
         if s["area_id"] == 3 and s["is_enabled"] and not s["is_occupied"]),
        None,
    )
    c.check("区域 3 存在空闲启用货位", True, free_slot is not None, key=True,
            summary=f"选定货位 {free_slot}")
    inbound_tracking = f"C-APP-{ts}"
    r = c.req(staff, "入库包裹并分配货位", "POST", "/api/parcels", body={
        "company_id": 1, "tracking_no": inbound_tracking, "customer_id": 1,
        "area_id": 3, "slot_no": free_slot,
    })
    code = (r.data or {}).get("pickup_code")
    code_ok = isinstance(code, str) and re.fullmatch(r"\d{6}", code) is not None
    if code_ok:
        rec.secret_codes.add(code)
    c.check("入库成功返回 200 且状态 WAITING", True,
            r.status == 200 and r.code == 0 and r.data.get("status") == "WAITING", key=True,
            summary=f"HTTP {r.status}，parcel_id={((r.data or {}).get('parcel_id'))}，status=WAITING")
    c.check("返回 6 位数字取件码（仅本次明文）", True, code_ok, key=True,
            summary="取件码为 6 位数字（证据日志已脱敏）")
    state["inbound_parcel_id"] = r.data.get("parcel_id")
    state["inbound_tracking"] = inbound_tracking
    state["inbound_slot"] = free_slot
    state["inbound_code"] = code
    parcel_id = state["inbound_parcel_id"]
    c.check("返回的运单号/货位与请求一致", True,
            r.data.get("tracking_no") == inbound_tracking and r.data.get("slot_no") == free_slot
            and r.data.get("area_id") == 3)

    enc_row = rec.query(
        "SELECT pickup_code_enc, pickup_code_hash FROM parcel WHERE parcel_id = %s", (parcel_id,)
    )[0]
    decrypted = crypto.decrypt_pickup_code(enc_row["pickup_code_enc"], rec.aes_key)
    hmac_ok = crypto.verify_pickup_code(code or "", enc_row["pickup_code_hash"],
                                        bytes.fromhex(os.environ["PICKUP_CODE_HMAC_KEY"]))
    c.check("库中 AES-GCM 密文可解出返回的取件码", True, decrypted == code)
    c.check("库中 HMAC 摘要与返回的取件码核验一致", True, hmac_ok)
    rows = c.db(
        "核对取件码相关列（仅密文与摘要，无明文列）",
        """SELECT column_name AS column_name FROM information_schema.columns
           WHERE table_schema = DATABASE() AND table_name = 'parcel'
             AND column_name LIKE '%pickup_code%' ORDER BY column_name""",
    )
    # MySQL 8 用 STORED 生成列 waiting_pickup_code_key 实现 WAITING 取件码唯一索引；
    # 表内仍无明文取件码列，只有密文、HMAC 摘要与条件唯一键生成列。
    c.check("parcel 表仅保存取件码密文、摘要与条件唯一键生成列（无明文列）",
            ["pickup_code_enc", "pickup_code_hash", "waiting_pickup_code_key"],
            [row["column_name"] for row in rows], key=True)
    rows = c.db(
        "核对包裹状态与 INBOUND 事件",
        """SELECT p.status, p.area_id, p.slot_no,
                  (SELECT COUNT(*) FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'INBOUND'
                     AND e.before_status IS NULL AND e.after_status = 'WAITING') AS inbound_events
           FROM parcel AS p WHERE p.parcel_id = %s""", (parcel_id,),
    )
    c.check("包裹状态 WAITING 且写入 INBOUND 事件", {"status": "WAITING", "area_id": 3,
            "slot_no": free_slot, "inbound_events": 1}, rows[0], key=True)
    r_opts2 = c.req(staff, "入库后重新读取货位占用选项", "GET", "/api/reference/options")
    slot_state = next(
        (s for s in (r_opts2.data or {}).get("slots", [])
         if s["area_id"] == 3 and s["slot_no"] == free_slot), None
    )
    c.check("新入库占用的货位在选项中标记为已占用", True,
            slot_state is not None and slot_state["is_occupied"] is True, key=True)
    c.check("数据库中该货位存在 1 条待取包裹", 1, slot_waiting_count(rec, 3, free_slot))

    free_slot2 = next(
        (s["slot_no"] for s in (r_opts2.data or {}).get("slots", [])
         if s["area_id"] == 3 and s["is_enabled"] and not s["is_occupied"]),
        None,
    )
    r = c.req(staff, "相同 (company_id, tracking_no) 重复入库", "POST", "/api/parcels", body={
        "company_id": 1, "tracking_no": inbound_tracking, "customer_id": 1,
        "area_id": 3, "slot_no": free_slot2,
    })
    c.check("重复运单被拒绝 409", 409, r.status, key=True)
    c.check("重复运单提示", "该快递公司的运单号已入库，不能重复登记", r.message)
    r = c.req(staff, "向已占用货位再次入库", "POST", "/api/parcels", body={
        "company_id": 1, "tracking_no": f"C-APP2-{ts}", "customer_id": 1,
        "area_id": 3, "slot_no": free_slot,
    })
    c.check("已占用货位再次入库被拒绝 409", 409, r.status, key=True)
    c.check("占用货位冲突提示", "货位已被占用，请选择其他货位", r.message)
    rows = c.db(
        "核对重复入库未产生新包裹",
        "SELECT COUNT(*) AS n FROM parcel WHERE tracking_no IN (%s, %s)",
        (inbound_tracking, f"C-APP2-{ts}"),
    )
    c.check("重复入库未产生额外包裹", 1, rows[0]["n"])
    c.finish()

    # ---------------- F-04 用户查询本人包裹 ----------------
    c = rec.start(
        "F-04", "用户查询本人包裹",
        "用户 test_customer_01（customer_id=1）GET /api/me/parcels；再 GET /api/me/parcels/<本人待取包裹>；"
        "与数据库按 customer_id 对照包裹集合及待取包裹的取件码。",
        "仅返回本人包裹；待取包裹附带 6 位取件码且与库中密文解密一致，历史包裹取件码为 null；"
        "不包含他人包裹。",
    )
    r = c.req(customer, "客户查询本人全部包裹", "GET", "/api/me/parcels")
    items = (r.data or {}).get("items", [])
    own_rows = rec.query(
        "SELECT parcel_id, status FROM parcel WHERE customer_id = 1 ORDER BY parcel_id"
    )
    own_ids = {row["parcel_id"] for row in own_rows}
    item_ids = {item["parcel_id"] for item in items}
    other_row = rec.query(
        """SELECT parcel_id FROM parcel WHERE customer_id <> 1 AND status = 'WAITING'
           ORDER BY parcel_id LIMIT 1"""
    )[0]
    c.check("本人包裹数量与数据库一致", len(own_rows), len(items), key=True)
    c.check("返回包裹集合与本人 parcel_id 集合完全一致", own_ids, item_ids, key=True)
    c.check("结果不含他人包裹", False, other_row["parcel_id"] in item_ids)
    enc_map = {
        row["parcel_id"]: row["pickup_code_enc"]
        for row in rec.query("SELECT parcel_id, pickup_code_enc FROM parcel WHERE customer_id = 1")
    }
    waiting_items = [item for item in items if item["status"] == "WAITING"]
    code_match = all(
        item.get("pickup_code") == crypto.decrypt_pickup_code(
            enc_map[item["parcel_id"]], rec.aes_key
        ) and re.fullmatch(r"\d{6}", item.get("pickup_code") or "") is not None
        for item in waiting_items
    )
    non_waiting_ok = all(item.get("pickup_code") is None for item in items
                         if item["status"] != "WAITING")
    c.check("待取包裹均带取件码且与库中密文解密一致", True,
            bool(waiting_items) and code_match, key=True,
            summary=f"本人 {len(items)} 件，待取 {len(waiting_items)} 件取件码均一致（日志已脱敏）")
    c.check("已取件/已退回包裹不返回取件码", True, non_waiting_ok)
    for item in waiting_items:
        rec.secret_codes.add(item.get("pickup_code") or "")
    c.check("响应手机号均为脱敏格式", True,
            all(re.fullmatch(r"\d{3}\*{4}\d{4}", item["masked_phone"]) for item in items))

    own_waiting = next(item for item in items if item["status"] == "WAITING")
    r = c.req(customer, "客户查看本人待取包裹详情", "GET",
              f"/api/me/parcels/{own_waiting['parcel_id']}")
    detail_code = (r.data or {}).get("pickup_code")
    db_code = crypto.decrypt_pickup_code(
        enc_map[own_waiting["parcel_id"]], rec.aes_key
    )
    c.check("本人包裹详情返回 200 且取件码与库中一致", True,
            r.status == 200 and r.code == 0 and detail_code == db_code
            and re.fullmatch(r"\d{6}", detail_code or "") is not None, key=True,
            summary=f"parcel_id={own_waiting['parcel_id']}，取件码一致（日志已脱敏）")
    c.check("本人包裹详情含异常与事件时间线", True,
            isinstance(r.data.get("exceptions"), list) and isinstance(r.data.get("events"), list)
            and len(r.data.get("events", [])) >= 1)
    rec.secret_codes.add(detail_code or "")
    c.finish()

    # ---------------- F-05 工作人员多条件检索 ----------------
    c = rec.start(
        "F-05", "工作人员多条件检索",
        "工作人员 GET /api/parcels 依次按 company_id=2、tracking_no（新入库运单及通配符 %）、"
        "customer=收件人姓名、company_id=1+customer+status=WAITING 组合过滤，与数据库独立查询对照。",
        "按公司/运单号/收件人/状态及组合条件过滤结果与数据库完全一致；LIKE 通配符被转义不会返回全部。",
    )
    r = c.req(staff, "按快递公司过滤", "GET", "/api/parcels",
              params={"company_id": 2, "limit": 200})
    items = (r.data or {}).get("items", [])
    expected_n = rec.query("SELECT COUNT(*) AS n FROM parcel WHERE company_id = 2")[0]["n"]
    c.check("按公司过滤结果数与数据库一致", expected_n, len(items), key=True)
    c.check("按公司过滤结果全部属于该公司", True,
            all(item["company_id"] == 2 for item in items))

    r = c.req(staff, "按运单号精确过滤新入库包裹", "GET", "/api/parcels",
              params={"tracking_no": inbound_tracking, "limit": 200})
    items = (r.data or {}).get("items", [])
    c.check("按运单号精确过滤返回唯一包裹", [state["inbound_parcel_id"]],
            [item["parcel_id"] for item in items], key=True)
    r = c.req(staff, "按运单号子串过滤", "GET", "/api/parcels",
              params={"tracking_no": f"APP-{ts}", "limit": 200})
    items = (r.data or {}).get("items", [])
    c.check("按运单号子串过滤命中新入库包裹", True,
            state["inbound_parcel_id"] in {item["parcel_id"] for item in items}
            and len(items) >= 1)
    r = c.req(staff, "运单号输入通配符 % 检索", "GET", "/api/parcels",
              params={"tracking_no": "%", "limit": 200})
    c.check("通配符 % 被转义，不返回全部包裹", 0, len((r.data or {}).get("items", [])), key=True)

    customer_name = rec.query(
        "SELECT name FROM customer WHERE customer_id = 1"
    )[0]["name"]
    r = c.req(staff, "按收件人姓名过滤", "GET", "/api/parcels",
              params={"customer": customer_name, "limit": 200})
    items = (r.data or {}).get("items", [])
    expected_n = rec.query(
        """SELECT COUNT(*) AS n FROM parcel AS p JOIN customer AS c ON c.customer_id = p.customer_id
           WHERE c.name = %s""", (customer_name,),
    )[0]["n"]
    c.check("按收件人姓名过滤结果数与数据库一致", expected_n, len(items))
    c.check("按收件人过滤结果均为该收件人", True,
            all(item["customer_id"] == 1 for item in items))

    r = c.req(staff, "组合条件过滤（公司+收件人+状态）", "GET", "/api/parcels", params={
        "company_id": 1, "customer": customer_name, "status": "WAITING", "limit": 200,
    })
    items = (r.data or {}).get("items", [])
    oracle = rec.query(
        """SELECT p.parcel_id FROM parcel AS p JOIN customer AS c ON c.customer_id = p.customer_id
           WHERE p.company_id = 1 AND p.status = 'WAITING' AND c.name = %s
           ORDER BY p.parcel_id""", (customer_name,),
    )
    c.check("组合条件过滤结果与数据库一致", True,
            sorted(item["parcel_id"] for item in items) == [row["parcel_id"] for row in oracle]
            and len(items) >= 1, key=True,
            summary=f"组合条件命中 {len(items)} 条，与数据库一致")
    c.finish()

    # ---------------- F-06 正常取件 ----------------
    c = rec.start(
        "F-06", "正常取件（取件码核验、记录/状态/事件/审计与货位释放）",
        "工作人员对待取包裹（无未解决异常）POST /api/parcels/<id>/pickup，提交由库中 AES-GCM 密文解密"
        "得到的正确 6 位取件码（证据日志已脱敏）；随后重复提交同一包裹取件请求。",
        "取件成功 200：写入 pickup_record、状态改为 PICKED_UP、写入 PICKUP 事件与审计各 1 条（同一事务），"
        "货位释放；重复取件返回 409。",
    )
    p06 = pick_waiting_parcel(rec, used_parcels)
    slot06 = parcel_slot(rec, p06)
    code06 = rec.decrypt_code(p06)
    c.note("取件目标", f"parcel_id={p06}，货位 区域 {slot06[0]} / {slot06[1]} 号，"
                       "正确取件码由库中密文解密得到（脱敏）")
    r = c.req(staff, "核验正确取件码并办理取件", "POST", f"/api/parcels/{p06}/pickup",
              body={"pickup_code": code06})
    d = r.data or {}
    c.check("取件成功返回 200 与 PICKED_UP", True,
            r.status == 200 and r.code == 0 and d.get("status") == "PICKED_UP"
            and d.get("parcel_id") == p06 and d.get("slot_released") is True, key=True,
            summary=f"HTTP {r.status}，pickup_id={d.get('pickup_id')}，status=PICKED_UP，slot_released=True")
    rows = c.db(
        "核对包裹状态、取件记录与 PICKUP 事件",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS pickup_rows,
                  (SELECT pr.handled_by FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS handled_by,
                  (SELECT COUNT(*) FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'PICKUP'
                     AND e.before_status = 'WAITING' AND e.after_status = 'PICKED_UP') AS pickup_events
           FROM parcel AS p WHERE p.parcel_id = %s""", (p06,),
    )
    staff_emp = rec.query(
        """SELECT e.employee_id, a.account_id FROM employee AS e
           JOIN account AS a ON a.account_id = e.account_id WHERE a.username = %s""",
        (STAFF_USER,),
    )[0]
    c.check("状态 PICKED_UP、取件记录 1 条、PICKUP 事件 1 条", True,
            rows[0]["status"] == "PICKED_UP" and rows[0]["pickup_rows"] == 1
            and rows[0]["handled_by"] == staff_emp["employee_id"]
            and rows[0]["pickup_events"] == 1, key=True)
    audit = c.db(
        "核对 PICKUP 审计日志（actor/target/result）",
        """SELECT action, result, actor_account_id, target_type, target_id
           FROM security_audit_log
           WHERE action = 'PICKUP' AND target_type = 'PARCEL' AND target_id = %s""", (p06,),
    )
    c.check("PICKUP 审计日志 1 条且操作者为工作人员账号", True,
            len(audit) == 1 and audit[0]["result"] == "SUCCESS"
            and audit[0]["actor_account_id"] == staff_emp["account_id"], key=True)
    c.check("取件后货位已释放（库中无待取包裹占用且选项为未占用）", True,
            slot_waiting_count(rec, *slot06) == 0, key=True,
            summary=f"货位 {slot06[0]}-{slot06[1]} 待取占用数=0")
    r_opts = c.req(staff, "核验货位选项已释放", "GET", "/api/reference/options")
    slot_opts = next((s for s in (r_opts.data or {}).get("slots", [])
                      if s["area_id"] == slot06[0] and s["slot_no"] == slot06[1]), None)
    c.check("参考选项中该货位 is_occupied=False", True,
            slot_opts is not None and slot_opts["is_occupied"] is False)
    r = c.req(staff, "重复对已取件包裹发起取件", "POST", f"/api/parcels/{p06}/pickup",
              body={"pickup_code": code06})
    c.check("重复取件被拒绝 409", 409, r.status, key=True)
    c.check("重复取件提示", "包裹当前状态不可办理取件", r.message)
    rows = c.db("核对重复取件未新增取件记录",
                "SELECT COUNT(*) AS n FROM pickup_record WHERE parcel_id = %s", (p06,))
    c.check("取件记录仍为 1 条", 1, rows[0]["n"])
    c.finish()

    # ---------------- F-07 异常登记与处理 ----------------
    c = rec.start(
        "F-07", "异常登记与处理（OPEN 禁止取件，RESOLVED 后可继续）",
        "工作人员对无异常待取包裹 POST /api/parcels/<id>/exceptions 登记 DAMAGED 异常，重复登记；"
        "异常 OPEN 时以正确取件码取件；GET /api/exceptions 查询；POST /api/exceptions/<id>/resolve 解决"
        "并重复解决；解决后再次取件。",
        "登记成功状态 OPEN、重复登记 409；OPEN 期间取件被 409 拒绝且不改状态；解决后状态 RESOLVED 并"
        "写 EXCEPTION_RESOLVE 事件与审计；随后正常取件成功并释放货位。",
    )
    p07 = pick_waiting_parcel(rec, used_parcels)
    slot07 = parcel_slot(rec, p07)
    code07 = rec.decrypt_code(p07)
    r = c.req(staff, "登记包裹异常", "POST", f"/api/parcels/{p07}/exceptions", body={
        "exception_type": "DAMAGED", "description": "外包装破损，待收件人确认（应用测试虚构数据）",
    })
    d = r.data or {}
    exc_id = d.get("exception_id")
    c.check("异常登记成功且状态 OPEN", True,
            r.status == 200 and r.code == 0 and d.get("status") == "OPEN"
            and d.get("parcel_id") == p07 and isinstance(exc_id, int), key=True,
            summary=f"HTTP {r.status}，exception_id={exc_id}，status=OPEN")
    r = c.req(staff, "为同一包裹重复登记异常", "POST", f"/api/parcels/{p07}/exceptions", body={
        "exception_type": "OTHER", "description": "重复登记测试",
    })
    c.check("重复登记 OPEN 异常被拒绝 409", 409, r.status, key=True)
    c.check("重复登记提示", "该包裹已有未解决的异常", r.message)
    r = c.req(staff, "异常 OPEN 期间以正确取件码取件", "POST", f"/api/parcels/{p07}/pickup",
              body={"pickup_code": code07})
    c.check("OPEN 异常阻断取件 409", 409, r.status, key=True)
    c.check("阻断取件提示", "该包裹存在未解决异常，暂不能取件", r.message)
    rows = c.db(
        "核对阻断后业务状态未变",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS pickup_rows
           FROM parcel AS p WHERE p.parcel_id = %s""", (p07,),
    )
    c.check("阻断后仍为 WAITING 且无取件记录", {"status": "WAITING", "pickup_rows": 0}, rows[0])
    r = c.req(staff, "按包裹查询异常列表", "GET", "/api/exceptions",
              params={"parcel_id": p07, "limit": 20})
    ex_items = (r.data or {}).get("items", [])
    c.check("异常列表按 parcel_id 查询到 1 条 OPEN 异常", True,
            len(ex_items) == 1 and ex_items[0]["exception_id"] == exc_id
            and ex_items[0]["status"] == "OPEN", key=True)
    r = c.req(staff, "解决异常", "POST", f"/api/exceptions/{exc_id}/resolve", body={
        "resolution": "已联系收件人确认，重新包装后继续派送（应用测试虚构数据）",
    })
    c.check("异常解决成功且状态 RESOLVED", True,
            r.status == 200 and r.code == 0 and r.data.get("status") == "RESOLVED"
            and r.data.get("exception_id") == exc_id, key=True,
            summary=f"HTTP {r.status}，exception_id={exc_id}，status=RESOLVED")
    r = c.req(staff, "重复解决同一异常", "POST", f"/api/exceptions/{exc_id}/resolve", body={
        "resolution": "重复处理测试",
    })
    c.check("重复解决异常被拒绝 409", 409, r.status)
    rows = c.db(
        "核对异常记录、事件与审计",
        """SELECT e.status, e.resolved_by, (e.resolved_at IS NOT NULL) AS has_resolved_at, e.resolution,
                  (SELECT COUNT(*) FROM parcel_event AS pe
                   WHERE pe.parcel_id = e.parcel_id AND pe.event_type = 'EXCEPTION_OPEN') AS open_events,
                  (SELECT COUNT(*) FROM parcel_event AS pe
                   WHERE pe.parcel_id = e.parcel_id AND pe.event_type = 'EXCEPTION_RESOLVE') AS resolve_events
           FROM exception_record AS e WHERE e.exception_id = %s""", (exc_id,),
    )
    row = rows[0]
    c.check("异常记录含处理人/时间/说明，事件 EXCEPTION_OPEN 与 EXCEPTION_RESOLVE 各 1 条", True,
            row["status"] == "RESOLVED" and row["resolved_by"] == staff_emp["employee_id"]
            and row["has_resolved_at"] is True and "重新包装" in row["resolution"]
            and row["open_events"] == 1 and row["resolve_events"] == 1, key=True)
    audit = c.db(
        "核对 EXCEPTION_RESOLVE 审计",
        """SELECT log_id, action, result FROM security_audit_log
           WHERE action = 'EXCEPTION_RESOLVE' AND target_type = 'PARCEL' AND target_id = %s
           ORDER BY log_id""", (p07,),
    )
    c.check("EXCEPTION_RESOLVE 审计 1 条 SUCCESS", True,
            len(audit) == 1 and audit[0]["result"] == "SUCCESS")
    r = c.req(staff, "异常解决后再次取件", "POST", f"/api/parcels/{p07}/pickup",
              body={"pickup_code": code07})
    c.check("异常解决后可正常取件 PICKED_UP", True,
            r.status == 200 and (r.data or {}).get("status") == "PICKED_UP"
            and slot_waiting_count(rec, *slot07) == 0, key=True,
            summary=f"HTTP {r.status}，status=PICKED_UP，货位 {slot07[0]}-{slot07[1]} 已释放")
    rows = c.db(
        "核对解决后取件的记录与事件",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS pickup_rows,
                  (SELECT COUNT(*) FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'PICKUP') AS pickup_events
           FROM parcel AS p WHERE p.parcel_id = %s""", (p07,),
    )
    c.check("解决后取件记录/事件各 1 条", {"status": "PICKED_UP", "pickup_rows": 1,
            "pickup_events": 1}, rows[0])
    c.finish()

    # ---------------- F-08 包裹退回 ----------------
    c = rec.start(
        "F-08", "包裹退回",
        "工作人员对待取包裹 POST /api/parcels/<id>/return 提交退回原因；核对状态、事件（人员/时间/原因）"
        "与审计、货位释放；再重复退回并对已退回包裹尝试取件。",
        "退回成功：状态 RETURNED，写入 RETURN 事件（操作人员、时间、原因）与 RETURN 审计，货位释放；"
        "重复退回或取件均返回 409。",
    )
    p08 = pick_waiting_parcel(rec, used_parcels)
    slot08 = parcel_slot(rec, p08)
    reason08 = "收件人长期未取，按规定退回（应用测试虚构数据）"
    r = c.req(staff, "办理包裹退回", "POST", f"/api/parcels/{p08}/return",
              body={"reason": reason08})
    c.check("退回成功返回 200 与 RETURNED", True,
            r.status == 200 and r.code == 0 and r.data.get("status") == "RETURNED"
            and r.data.get("slot_released") is True, key=True,
            summary=f"HTTP {r.status}，parcel_id={p08}，status=RETURNED，slot_released=True")
    rows = c.db(
        "核对包裹状态与 RETURN 事件（人员/时间/原因）",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'RETURN') AS return_events,
                  (SELECT e.operated_by FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'RETURN') AS operated_by,
                  (SELECT e.remark FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'RETURN') AS remark,
                  (SELECT COUNT(*) FROM parcel_event AS e
                   WHERE e.parcel_id = p.parcel_id AND e.event_type = 'RETURN'
                     AND e.before_status = 'WAITING' AND e.after_status = 'RETURNED'
                     AND e.occurred_at IS NOT NULL) AS full_event
           FROM parcel AS p WHERE p.parcel_id = %s""", (p08,),
    )
    row = rows[0]
    c.check("状态 RETURNED，RETURN 事件含操作人员/时间/原因", True,
            row["status"] == "RETURNED" and row["return_events"] == 1
            and row["operated_by"] == staff_emp["employee_id"] and row["remark"] == reason08
            and row["full_event"] == 1, key=True)
    audit = c.db(
        "核对 RETURN 审计",
        """SELECT log_id, result, actor_account_id FROM security_audit_log
           WHERE action = 'RETURN' AND target_type = 'PARCEL' AND target_id = %s""", (p08,),
    )
    c.check("RETURN 审计 1 条 SUCCESS 且操作者为工作人员账号", True,
            len(audit) == 1 and audit[0]["result"] == "SUCCESS"
            and audit[0]["actor_account_id"] == staff_emp["account_id"])
    c.check("退回后货位已释放", 0, slot_waiting_count(rec, *slot08), key=True)
    r = c.req(staff, "重复退回同一包裹", "POST", f"/api/parcels/{p08}/return",
              body={"reason": "重复退回测试"})
    c.check("重复退回被拒绝 409", 409, r.status, key=True)
    c.check("重复退回提示", "仅待取件状态的包裹可以办理退回", r.message)
    r = c.req(staff, "对已退回包裹发起取件", "POST", f"/api/parcels/{p08}/pickup",
              body={"pickup_code": "000000"})
    c.check("已退回包裹取件被拒绝 409", 409, r.status)
    c.check("已退回包裹取件提示", "包裹当前状态不可办理取件", r.message)
    c.finish()

    # ---------------- F-09 统计查询 ----------------
    c = rec.start(
        "F-09", "统计查询（视图与 Q1—Q13 口径）",
        "工作人员依次 GET /api/statistics/overview、companies、monthly、occupancy、overdue、security，"
        "各字段与数据库基础表/视图独立查询对照。",
        "总览计数、公司统计、月度趋势、区域占用率、滞留列表与安全事件统计均与数据库数据分布一致；"
        "公司维度合计等于包裹总数；近 7 天汇总等于按日统计之和。",
    )
    r = c.req(staff, "统计总览 /api/statistics/overview", "GET", "/api/statistics/overview")
    overview = r.data or {}
    status_rows = rec.query("SELECT status, COUNT(*) AS n FROM parcel GROUP BY status")
    by_status = {row["status"]: int(row["n"]) for row in status_rows}
    total = sum(by_status.values())
    exc_counts = rec.query(
        """SELECT COUNT(*) AS total,
                  COALESCE(SUM(CASE WHEN status = 'OPEN' THEN 1 ELSE 0 END), 0) AS open
           FROM exception_record"""
    )[0]
    slot_counts = rec.query(
        """SELECT COALESCE(SUM(CASE WHEN is_enabled = 1 THEN 1 ELSE 0 END), 0) AS enabled,
                  COALESCE(SUM(CASE WHEN is_enabled = 1 AND is_occupied = 1 THEN 1 ELSE 0 END), 0)
                      AS occupied
           FROM (
               SELECT s.is_enabled,
                      EXISTS (SELECT 1 FROM parcel AS p
                              WHERE p.area_id = s.area_id AND p.slot_no = s.slot_no
                                AND p.status = 'WAITING') AS is_occupied
               FROM storage_slot AS s
           ) AS t"""
    )[0]
    customer_count = rec.query("SELECT COUNT(*) AS n FROM customer")[0]["n"]
    overdue_count = rec.query(
        """SELECT COUNT(*) AS n FROM parcel
           WHERE status = 'WAITING'
             AND arrived_at < DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL 3 DAY)"""
    )[0]["n"]
    today_inbound = rec.query(
        """SELECT COUNT(*) AS n FROM parcel
           WHERE arrived_at >= CAST(CURDATE() AS DATETIME)"""
    )[0]["n"]
    enabled, occupied = int(slot_counts["enabled"]), int(slot_counts["occupied"])
    open_exceptions = int(exc_counts["open"])
    oracle_overview = {
        "waiting_count": by_status.get("WAITING", 0),
        "picked_up_count": by_status.get("PICKED_UP", 0),
        "returned_count": by_status.get("RETURNED", 0),
        "total_parcels": total,
        "today_inbound": today_inbound,
        "overdue_count": overdue_count,
        "open_exception_count": open_exceptions,
        "exception_count": int(exc_counts["total"]),
        "enabled_slot_count": enabled,
        "occupied_slot_count": occupied,
        "occupancy_percent": round(100.0 * occupied / enabled, 2) if enabled else 0.0,
        "customer_count": customer_count,
    }
    actual_overview = {key: overview.get(key) for key in oracle_overview}
    c.check("总览 12 项计数与独立 SQL 对照一致", oracle_overview, actual_overview, key=True,
            summary=f"12 项一致（总包裹 {total}，待取 {by_status.get('WAITING', 0)}，"
                    f"货位 {occupied}/{enabled}，滞留 {overdue_count}，开放异常 {open_exceptions}）")

    r = c.req(staff, "公司统计 /api/statistics/companies", "GET", "/api/statistics/companies")
    companies = (r.data or {}).get("items", [])
    oracle_companies = rec.query(
        """SELECT cc.company_id, cc.company_name,
                  COUNT(p.parcel_id) AS inbound_count,
                  COALESCE(SUM(CASE WHEN p.status = 'PICKED_UP' THEN 1 ELSE 0 END), 0) AS picked_up_count,
                  COALESCE(SUM(CASE WHEN p.status = 'WAITING' THEN 1 ELSE 0 END), 0) AS waiting_count,
                  COALESCE(SUM(CASE WHEN p.status = 'RETURNED' THEN 1 ELSE 0 END), 0) AS returned_count,
                  COALESCE(SUM(CASE WHEN p.status = 'WAITING'
                                    AND p.arrived_at < DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL 3 DAY)
                                    THEN 1 ELSE 0 END), 0) AS overdue_count
           FROM courier_company AS cc LEFT JOIN parcel AS p ON p.company_id = cc.company_id
           GROUP BY cc.company_id, cc.company_name ORDER BY cc.company_id"""
    )
    c.check("公司统计 4 列计数与独立 SQL 对照一致", oracle_companies, companies)
    c.check("各公司入库合计等于包裹总数", total, sum(item["inbound_count"] for item in companies),
            key=True, summary=f"公司维度 {len(companies)} 行，合计 {total} = 包裹总数")

    r = c.req(staff, "月度趋势 /api/statistics/monthly", "GET", "/api/statistics/monthly")
    monthly = {item["month"]: item for item in (r.data or {}).get("items", [])}
    oracle_in = {
        row["month"]: int(row["n"]) for row in rec.query(
            """SELECT DATE_FORMAT(arrived_at, '%Y-%m') AS month, COUNT(*) AS n
               FROM parcel GROUP BY DATE_FORMAT(arrived_at, '%Y-%m')"""
        )
    }
    oracle_pick = {
        row["month"]: int(row["n"]) for row in rec.query(
            """SELECT DATE_FORMAT(picked_up_at, '%Y-%m') AS month, COUNT(*) AS n
               FROM pickup_record GROUP BY DATE_FORMAT(picked_up_at, '%Y-%m')"""
        )
    }
    months = sorted(set(oracle_in) | set(oracle_pick))
    oracle_monthly = {
        month: {"month": month, "inbound_count": oracle_in.get(month, 0),
                "pickup_count": oracle_pick.get(month, 0)}
        for month in months
    }
    c.check("月度入库/取件按各自时间独立聚合一致", oracle_monthly, monthly, key=True,
            summary=f"{len(oracle_monthly)} 个月份一致，入库合计 {sum(oracle_in.values())}，"
                    f"取件合计 {sum(oracle_pick.values())}")

    r = c.req(staff, "区域占用率 /api/statistics/occupancy", "GET", "/api/statistics/occupancy")
    occupancy = (r.data or {}).get("items", [])
    area_rows = rec.query("SELECT area_id, area_name FROM storage_area ORDER BY area_id")
    enabled_rows = rec.query(
        """SELECT area_id,
                  COALESCE(SUM(CASE WHEN is_enabled = 1 THEN 1 ELSE 0 END), 0) AS enabled_slots
           FROM storage_slot GROUP BY area_id"""
    )
    occupied_rows = rec.query(
        """SELECT s.area_id, COUNT(*) AS occupied_slots
           FROM parcel AS p
           JOIN storage_slot AS s ON s.area_id = p.area_id AND s.slot_no = p.slot_no
           WHERE p.status = 'WAITING' AND s.is_enabled = 1
           GROUP BY s.area_id"""
    )
    enabled_map = {row["area_id"]: int(row["enabled_slots"]) for row in enabled_rows}
    occupied_map = {row["area_id"]: int(row["occupied_slots"]) for row in occupied_rows}
    oracle_occupancy = [
        {
            "area_id": area["area_id"], "area_name": area["area_name"],
            "enabled_slots": enabled_map.get(area["area_id"], 0),
            "occupied_slots": occupied_map.get(area["area_id"], 0),
            "occupancy_percent": round(
                100.0 * occupied_map.get(area["area_id"], 0) / enabled_map[area["area_id"]], 2
            ) if enabled_map.get(area["area_id"]) else None,
        }
        for area in area_rows
    ]
    c.check("区域占用率按启用货位口径与独立 SQL 一致", oracle_occupancy, occupancy, key=True,
            summary=f"{len(occupancy)} 个区域一致（占用率分母仅启用货位）")

    r = c.req(staff, "滞留列表 /api/statistics/overdue", "GET", "/api/statistics/overdue")
    overdue = (r.data or {}).get("items", [])
    oracle_overdue = rec.query(
        """SELECT p.parcel_id,
                  EXISTS (SELECT 1 FROM exception_record AS e
                          WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN') AS has_open
           FROM parcel AS p
           WHERE p.status = 'WAITING'
             AND p.arrived_at < DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL 3 DAY)
           ORDER BY p.parcel_id"""
    )
    oracle_overdue_map = {row["parcel_id"]: row["has_open"] for row in oracle_overdue}
    api_overdue_map = {item["parcel_id"]: item["has_open_exception"] for item in overdue}
    days_ok = all(
        item["overdue_days"] >= 3 and re.fullmatch(r"\d{3}\*{4}\d{4}", item["masked_phone"])
        for item in overdue
    )
    c.check("滞留包裹集合/开放异常标记与数据库一致", oracle_overdue_map, api_overdue_map, key=True,
            summary=f"滞留 {len(overdue)} 件与数据库一致，overdue_days≥3 且手机号脱敏")
    c.check("滞留列表每项 overdue_days≥3 且手机号脱敏", True, days_ok)

    r = c.req(staff, "安全事件统计 /api/statistics/security", "GET", "/api/statistics/security")
    security = r.data or {}
    oracle_daily = rec.query(
        """SELECT DATE_FORMAT(occurred_at, '%Y-%m-%d') AS event_date,
                  COALESCE(SUM(CASE WHEN action = 'LOGIN' AND result IN ('DENIED', 'FAILED')
                                    THEN 1 ELSE 0 END), 0) AS login_failures,
                  COALESCE(SUM(CASE WHEN action = 'PICKUP_VERIFY_FAIL'
                                     AND result IN ('DENIED', 'FAILED') THEN 1 ELSE 0 END), 0)
                      AS pickup_verify_failures,
                  COALESCE(SUM(CASE WHEN action = 'PERMISSION_DENIED'
                                     AND result IN ('DENIED', 'FAILED') THEN 1 ELSE 0 END), 0)
                      AS permission_denials
           FROM security_audit_log
           GROUP BY DATE_FORMAT(occurred_at, '%Y-%m-%d')
           ORDER BY event_date DESC"""
    )
    c.check("安全事件按日视图与独立聚合一致", oracle_daily, security.get("daily"))
    oracle_week = rec.query(
        """SELECT COALESCE(SUM(CASE WHEN action = 'LOGIN' THEN 1 ELSE 0 END), 0) AS login_failures,
                  COALESCE(SUM(CASE WHEN action = 'PICKUP_VERIFY_FAIL' THEN 1 ELSE 0 END), 0)
                      AS pickup_verify_failures,
                  COALESCE(SUM(CASE WHEN action = 'PERMISSION_DENIED' THEN 1 ELSE 0 END), 0)
                      AS permission_denials
           FROM security_audit_log
           WHERE occurred_at >= DATE_SUB(CURRENT_TIMESTAMP(6), INTERVAL 7 DAY)
             AND occurred_at <= CURRENT_TIMESTAMP(6) AND result IN ('DENIED', 'FAILED')"""
    )[0]
    c.check("近 7 天安全汇总与独立 SQL 一致且仅统计失败类", oracle_week,
            security.get("last_7_days"), key=True,
            summary=f"近 7 天失败类：登录失败 {oracle_week['login_failures']}、"
                    f"取件核验失败 {oracle_week['pickup_verify_failures']}、"
                    f"越权拒绝 {oracle_week['permission_denials']}")
    c.finish()

    # ---------------- F-10 基础数据维护 ----------------
    c = rec.start(
        "F-10", "基础数据维护与管理员审计查询",
        "管理员维护货位启停（停用空闲货位后工作人员入库、停用待取占用货位）、启停账号（F-02 学生账号，"
        "停用后旧会话访问 /api/auth/me）、新增/修改/删除快递公司（被引用公司 1 与新建未引用公司）、"
        "尝试停用当前登录管理员账号；最后查询审计日志列表、哈希链校验与登录尝试。",
        "停用货位后入库被拒 409、占用货位不可停用；停用账号立即生效（旧会话 401、数据库 is_active=false）；"
        "被引用数据删除被 409 拒绝，未引用数据可增改删；不能停用当前登录账号（422）；审计日志与登录尝试"
        "可查询且哈希链校验有效。",
    )
    r_opts = c.req(staff, "重新读取货位占用选项", "GET", "/api/reference/options")
    all_slots = (r_opts.data or {}).get("slots", [])
    free_slot10 = next(
        (s["slot_no"] for s in all_slots
         if s["area_id"] == 3 and s["is_enabled"] and not s["is_occupied"]),
        None,
    )
    r = c.req(admin, "停用区域 3 空闲货位", "PATCH",
              f"/api/admin/storage_slots/3/{free_slot10}", body={"is_enabled": False})
    c.check("停用空闲货位成功", True,
            r.status == 200 and r.code == 0 and r.data.get("is_enabled") is False, key=True,
            summary=f"HTTP {r.status}，货位 3-{free_slot10} is_enabled=False")
    r = c.req(staff, "向已停用货位入库", "POST", "/api/parcels", body={
        "company_id": 1, "tracking_no": f"C-SLOT-{ts}", "customer_id": 1,
        "area_id": 3, "slot_no": free_slot10,
    })
    c.check("停用货位入库被拒绝 409", 409, r.status, key=True)
    c.check("停用货位入库提示", "货位已停用，无法入库", r.message)
    rows = c.db("核对停用货位未产生包裹",
                "SELECT COUNT(*) AS n FROM parcel WHERE tracking_no = %s", (f"C-SLOT-{ts}",))
    c.check("停用货位未产生包裹", 0, rows[0]["n"])
    r = c.req(admin, "重新启用该货位", "PATCH",
              f"/api/admin/storage_slots/3/{free_slot10}", body={"is_enabled": True})
    c.check("重新启用货位成功", True,
            r.status == 200 and r.data.get("is_enabled") is True)
    r = c.req(admin, "尝试停用有待取包裹的货位", "PATCH",
              f"/api/admin/storage_slots/3/{state['inbound_slot']}", body={"is_enabled": False})
    c.check("停用待取占用货位被拒绝 409", 409, r.status, key=True)
    c.check("占用货位不可停用提示", "货位当前有待取包裹，不能停用", r.message)

    student_account_id = state["student_account_id"]
    r = c.req(admin, "停用学生账号", "POST", f"/api/admin/accounts/{student_account_id}/status",
              body={"is_active": False})
    c.check("停用账号成功", True,
            r.status == 200 and r.data.get("is_active") is False, key=True)
    rows = c.db("核对账号 is_active=false",
                "SELECT is_active FROM account WHERE account_id = %s", (student_account_id,))
    c.check("数据库账号已停用", False, rows[0]["is_active"])
    r = c.req(state["student_client"], "停用后使用旧会话访问 /api/auth/me", "GET", "/api/auth/me")
    c.check("停用账号的旧会话立即失效 401", 401, r.status, key=True)
    r = c.req(admin, "重新启用学生账号", "POST", f"/api/admin/accounts/{student_account_id}/status",
              body={"is_active": True})
    c.check("重新启用账号成功", True,
            r.status == 200 and r.data.get("is_active") is True)
    admin_account = rec.query("SELECT account_id FROM account WHERE username = %s", (ADMIN_USER,))[0]
    r = c.req(admin, "尝试停用当前登录的管理员账号", "POST",
              f"/api/admin/accounts/{admin_account['account_id']}/status", body={"is_active": False})
    c.check("不能停用当前登录账号 422", 422, r.status, key=True)
    c.check("不能停用当前账号提示", "不能停用当前登录的账号", r.message)
    rows = c.db("核对管理员账号仍启用",
                "SELECT is_active FROM account WHERE account_id = %s", (admin_account["account_id"],))
    c.check("管理员账号仍为启用", True, rows[0]["is_active"])

    r = c.req(admin, "删除被包裹引用的快递公司 1", "DELETE", "/api/admin/courier_companies/1")
    c.check("被引用快递公司删除被拒绝 409", 409, r.status, key=True)
    c.check("被引用数据不可删除提示", "该数据已被业务记录引用，无法删除", r.message)
    rows = c.db("核对被引用公司仍存在",
                "SELECT COUNT(*) AS n FROM courier_company WHERE company_id = 1")
    c.check("公司 1 仍存在", 1, rows[0]["n"])
    company_name = f"c_tmp_{ts}"
    r = c.req(admin, "新增未引用快递公司", "POST", "/api/admin/courier_companies",
              body={"company_name": company_name, "contact_phone": "010-00000000"})
    tmp_company_id = (r.data or {}).get("company_id")
    c.check("新增快递公司成功", True, r.status == 200 and isinstance(tmp_company_id, int), key=True)
    r = c.req(admin, "修改新建快递公司", "PATCH", f"/api/admin/courier_companies/{tmp_company_id}",
              body={"company_name": f"{company_name}_改", "contact_phone": "010-00000001"})
    c.check("修改快递公司成功", True,
            r.status == 200 and r.data.get("company_name") == f"{company_name}_改"
            and r.data.get("contact_phone") == "010-00000001")
    r = c.req(admin, "删除未被引用的快递公司", "DELETE",
              f"/api/admin/courier_companies/{tmp_company_id}")
    c.check("删除未引用快递公司成功", True,
            r.status == 200 and r.data.get("deleted") is True, key=True)
    rows = c.db("核对新建公司已删除",
                "SELECT COUNT(*) AS n FROM courier_company WHERE company_id = %s",
                (tmp_company_id,))
    c.check("新建公司已从数据库删除", 0, rows[0]["n"])

    r = c.req(admin, "管理员查询审计日志（前 5 条）", "GET", "/api/admin/audit_logs",
              params={"limit": 5})
    items = (r.data or {}).get("items", [])
    audit_total = (r.data or {}).get("total")
    c.check("管理员审计日志分页查询成功", True,
            r.status == 200 and len(items) == 5 and audit_total >= 5
            and all("prev_hash" in item and "row_hash" in item for item in items), key=True,
            summary=f"返回 5 条，共 {audit_total} 条，含前哈希/本行哈希")
    r = c.req(admin, "管理员按动作过滤审计日志 action=LOGIN", "GET", "/api/admin/audit_logs",
              params={"action": "LOGIN", "limit": 10})
    login_items = (r.data or {}).get("items", [])
    c.check("按动作过滤审计日志生效", True,
            r.status == 200 and len(login_items) >= 1
            and all(item["action"] == "LOGIN" for item in login_items), key=True)
    r = c.req(admin, "管理员校验审计哈希链", "GET", "/api/admin/audit_logs/verify")
    d = r.data or {}
    chain_rows = c.db("核对审计日志总条数", "SELECT COUNT(*) AS n FROM security_audit_log")
    c.check("审计哈希链校验有效", True,
            r.status == 200 and d.get("valid") is True and d.get("total_logs") == chain_rows[0]["n"],
            key=True, summary=f"valid={d.get('valid')}，共 {d.get('total_logs')} 条，"
                              f"最后 log_id={d.get('last_log_id')}")
    r = c.req(admin, "管理员查询登录尝试 username=test_customer_01", "GET",
              "/api/admin/login_attempts", params={"username": "test_customer_01", "limit": 10})
    d = r.data or {}
    attempts = d.get("items", [])
    c.check("登录尝试查询成功且按用户名过滤", True,
            r.status == 200 and len(attempts) >= 1
            and all("test_customer_01" in (item.get("username_attempted") or "")
                    or item.get("account_username") == "test_customer_01" for item in attempts),
            key=True, summary=f"命中 {len(attempts)} 条（共 {d.get('total')} 条）")
    c.finish()

    # ---------------- T-03 核验失败与审计留痕一致性 ----------------
    c = rec.start(
        "T-03", "核验失败与审计留痕的一致性",
        "记录失败前包裹/取件记录/事件/货位/登录失败计数快照；工作人员对无异常待取包裹提交错误 6 位取件码"
        "（与正确码不同）；请求返回 422 后再查询数据库。",
        "错误取件码返回 422（剩余 4 次）；PICKUP_VERIFY_FAIL 审计日志已提交 1 条；包裹仍 WAITING、"
        "无取件记录、事件数不变、货位仍占用；登录失败计数与 login_attempt 不受影响。",
    )
    p_t03 = pick_waiting_parcel(rec, used_parcels)
    slot_t03 = parcel_slot(rec, p_t03)
    code_t03 = rec.decrypt_code(p_t03)
    before = {
        "event_rows": rec.query(
            "SELECT COUNT(*) AS n FROM parcel_event WHERE parcel_id = %s", (p_t03,)
        )[0]["n"],
        "login_attempt_rows": rec.query(
            "SELECT COUNT(*) AS n FROM login_attempt WHERE account_id = %s",
            (staff_emp["account_id"],),
        )[0]["n"],
        "account": rec.query(
            "SELECT failed_attempts, locked_until FROM account WHERE account_id = %s",
            (staff_emp["account_id"],),
        )[0],
    }
    c.note("失败前快照", before)
    r = c.req(staff, "提交错误取件码核验", "POST", f"/api/parcels/{p_t03}/pickup",
              body={"pickup_code": wrong_code(code_t03)})
    c.check("错误取件码返回 422 且剩余 4 次", True,
            r.status == 422 and r.code == 422 and r.data.get("remaining_attempts") == 4, key=True,
            summary=f"HTTP {r.status}，remaining_attempts={(r.data or {}).get('remaining_attempts')}，"
                    f"message={r.message}")
    rows = c.db(
        "核对失败审计已提交且业务状态未变",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS pickup_rows,
                  (SELECT COUNT(*) FROM parcel_event AS pe WHERE pe.parcel_id = p.parcel_id)
                      AS event_rows,
                  (SELECT COUNT(*) FROM security_audit_log AS l
                   WHERE l.action = 'PICKUP_VERIFY_FAIL' AND l.result = 'FAILED'
                     AND l.target_type = 'PARCEL' AND l.target_id = p.parcel_id) AS fail_logs,
                  (SELECT COUNT(*) FROM security_audit_log AS l
                   WHERE l.action = 'PICKUP' AND l.target_id = p.parcel_id) AS pickup_logs
           FROM parcel AS p WHERE p.parcel_id = %s""", (p_t03,),
    )
    row = rows[0]
    c.check("失败审计 1 条 PICKUP_VERIFY_FAIL/FAILED，无 PICKUP 审计", True,
            row["fail_logs"] == 1 and row["pickup_logs"] == 0, key=True)
    c.check("业务状态未变：WAITING、无取件记录、事件数不变", True,
            row["status"] == "WAITING" and row["pickup_rows"] == 0
            and row["event_rows"] == before["event_rows"], key=True)
    c.check("货位仍被占用", 1, slot_waiting_count(rec, *slot_t03))
    after_account = rec.query(
        "SELECT failed_attempts, locked_until FROM account WHERE account_id = %s",
        (staff_emp["account_id"],),
    )[0]
    after_attempts = rec.query(
        "SELECT COUNT(*) AS n FROM login_attempt WHERE account_id = %s",
        (staff_emp["account_id"],),
    )[0]["n"]
    c.check("取件核验失败不影响账号登录失败计数", before["account"], after_account, key=True)
    c.check("取件核验失败不新增 login_attempt", before["login_attempt_rows"], after_attempts)
    fail_log = c.db(
        "核对失败审计明细",
        """SELECT actor_account_id, detail FROM security_audit_log
           WHERE action = 'PICKUP_VERIFY_FAIL' AND result = 'FAILED'
             AND target_type = 'PARCEL' AND target_id = %s ORDER BY log_id""", (p_t03,),
    )
    c.check("失败审计记录操作者与连续次数", True,
            fail_log[-1]["actor_account_id"] == staff_emp["account_id"]
            and "连续第 1 次" in fail_log[-1]["detail"])
    c.finish()

    # ---------------- P-01 用户甲读取用户乙的包裹 ----------------
    c = rec.start(
        "P-01", "用户甲读取用户乙的包裹",
        "用户 test_customer_01（customer_id=1）调用 GET /api/me/parcels/<用户乙的待取包裹编号>，"
        "并查询不存在的包裹编号 999999。",
        "访问他人包裹返回 403 且响应不包含用户乙的任何包裹数据；写入 PERMISSION_DENIED 越权审计；"
        "不存在的包裹返回 404。",
    )
    other = rec.query(
        """SELECT p.parcel_id, p.customer_id, p.tracking_no, c.name AS customer_name
           FROM parcel AS p JOIN customer AS c ON c.customer_id = p.customer_id
           WHERE p.customer_id <> 1 AND p.status = 'WAITING'
           ORDER BY p.parcel_id DESC LIMIT 1"""
    )[0]
    state["other_parcel"] = other
    r = c.req(customer, "客户甲请求客户乙的包裹详情", "GET",
              f"/api/me/parcels/{other['parcel_id']}")
    body_text = json.dumps(r.body, ensure_ascii=False)
    c.check("越权读取返回 403 且 data 为空", True,
            r.status == 403 and r.code == 403 and r.data is None, key=True,
            summary=f"HTTP {r.status}，message={r.message}，data=null")
    c.check("响应不含用户乙的运单号/姓名/取件码", True,
            other["tracking_no"] not in body_text and other["customer_name"] not in body_text
            and "pickup_code" not in body_text, key=True)
    rows = c.db(
        "核对越权审计日志 PERMISSION_DENIED",
        """SELECT log_id, action, result, actor_account_id, target_type, target_id, detail
           FROM security_audit_log
           WHERE action = 'PERMISSION_DENIED' AND actor_account_id = 1
             AND target_type = 'PARCEL' AND target_id = %s
           ORDER BY log_id DESC LIMIT 1""", (other["parcel_id"],),
    )
    c.check("写入 PERMISSION_DENIED 越权审计", True,
            len(rows) == 1 and rows[0]["result"] == "DENIED"
            and "他人包裹" in rows[0]["detail"], key=True)
    r = c.req(customer, "客户请求不存在的包裹", "GET", "/api/me/parcels/999999")
    c.check("不存在包裹返回 404", 404, r.status)
    c.finish()

    # ---------------- P-02 用户调用工作人员入库接口 ----------------
    c = rec.start(
        "P-02", "用户调用工作人员入库接口",
        "用户 test_customer_01 携带有效会话与 CSRF 令牌 POST /api/parcels（合法入库参数，"
        f"tracking_no=C-FORBID-{ts}）。",
        "请求被 403 拒绝，写入 PERMISSION_DENIED 审计，包裹与事件均未创建。",
    )
    r_opts = c.req(staff, "读取空闲货位选项", "GET", "/api/reference/options")
    free_slot02 = next(
        (s["slot_no"] for s in (r_opts.data or {}).get("slots", [])
         if s["area_id"] == 3 and s["is_enabled"] and not s["is_occupied"]),
        None,
    )
    forbid_tracking = f"C-FORBID-{ts}"
    r = c.req(customer, "客户调用入库接口 POST /api/parcels", "POST", "/api/parcels", body={
        "company_id": 1, "tracking_no": forbid_tracking, "customer_id": 1,
        "area_id": 3, "slot_no": free_slot02,
    })
    c.check("客户调用入库接口被拒绝 403", True,
            r.status == 403 and r.code == 403 and r.message == "无权执行该操作", key=True,
            summary=f"HTTP {r.status}，message={r.message}")
    rows = c.db(
        "核对包裹未创建且货位未被占用",
        """SELECT COUNT(*) AS parcel_rows FROM parcel WHERE tracking_no = %s""",
        (forbid_tracking,),
    )
    c.check("入库被拒后无包裹残留", 0, rows[0]["parcel_rows"], key=True)
    c.check("货位仍空闲", 0, slot_waiting_count(rec, 3, free_slot02))
    rows = c.db(
        "核对 PERMISSION_DENIED 审计（target=PARCEL）",
        """SELECT action, result, actor_account_id, target_type, detail
           FROM security_audit_log
           WHERE action = 'PERMISSION_DENIED' AND actor_account_id = 1
             AND target_type = 'PARCEL' AND detail LIKE '%/api/parcels%'
           ORDER BY log_id DESC LIMIT 1""",
    )
    c.check("越权调用入库写入 PERMISSION_DENIED 审计", True,
            len(rows) == 1 and rows[0]["result"] == "DENIED"
            and "POST /api/parcels" in rows[0]["detail"], key=True)
    c.finish()

    # ---------------- P-03 工作人员调用仅管理员接口 ----------------
    c = rec.start(
        "P-03", "工作人员调用仅管理员接口",
        "工作人员 test_employee_01 携带有效会话与 CSRF 令牌调用 GET /api/admin/customers 与 "
        f"POST /api/admin/courier_companies（company_name=c_staff_{ts}）。",
        "请求均被 403 拒绝，写入 PERMISSION_DENIED 审计，快递公司未创建。",
    )
    r = c.req(staff, "工作人员查询管理员用户列表", "GET", "/api/admin/customers")
    c.check("工作人员调用管理员查询接口被拒绝 403", True,
            r.status == 403 and r.message == "无权执行该操作", key=True,
            summary=f"GET /api/admin/customers → HTTP {r.status}，message={r.message}")
    r = c.req(staff, "工作人员调用管理员新增快递公司", "POST", "/api/admin/courier_companies",
              body={"company_name": f"c_staff_{ts}", "contact_phone": "010-00000002"})
    c.check("工作人员调用管理员写接口被拒绝 403", 403, r.status, key=True)
    rows = c.db(
        "核对快递公司未创建",
        "SELECT COUNT(*) AS n FROM courier_company WHERE company_name = %s",
        (f"c_staff_{ts}",),
    )
    c.check("管理员写接口未生效", 0, rows[0]["n"], key=True)
    rows = c.db(
        "核对工作人员的 PERMISSION_DENIED 审计",
        """SELECT log_id, action, result, actor_account_id, target_type, detail
           FROM security_audit_log
           WHERE action = 'PERMISSION_DENIED' AND actor_account_id = %s
           ORDER BY log_id DESC LIMIT 4""", (staff_emp["account_id"],),
    )
    details = [row["detail"] for row in rows]
    c.check("两次越权均写入 PERMISSION_DENIED 审计", True,
            all(row["result"] == "DENIED" for row in rows)
            and any("/api/admin/customers" in item for item in details)
            and any("/api/admin/courier_companies" in item for item in details), key=True)
    c.finish()

    # ---------------- P-04 停用账号登录 ----------------
    c = rec.start(
        "P-04", "停用账号登录",
        f"管理员创建学生测试账号 c_p04_{ts}，先正常登录建立会话；管理员 POST /api/admin/accounts/<id>/status "
        "is_active=false 停用；停用后的旧会话访问 /api/auth/me；再次以正确口令登录；最后恢复启用并登录。",
        "停用后登录返回 403 且不建立会话，login_attempt 记 FAIL_LOCKED（account disabled）、LOGIN 审计 DENIED；"
        "已有会话立即失效返回 401；恢复启用后可正常登录。",
    )
    p04_username = f"c_p04_{ts}"
    r = c.req(admin, "创建停用测试学生账号", "POST", "/api/admin/customers", body={
        "username": p04_username, "password": NEW_PASSWORD, "name": "停用测试学生",
        "phone": "13712345678", "customer_type": "STUDENT",
        "student_no": f"P04{ts}", "major": "软件工程",
    })
    p04_account_id = (r.data or {}).get("account_id")
    c.check("创建停用测试账号成功", True, r.status == 200 and isinstance(p04_account_id, int))
    p04_client = Client(app, "停用测试账号")
    r = c.req(p04_client, "停用前正常登录", "POST", "/api/auth/login",
              body={"username": p04_username, "password": NEW_PASSWORD}, csrf=False)
    p04_client.csrf = (r.data or {}).get("csrf_token")
    c.check("停用前登录成功", 200, r.status)
    r = c.req(admin, "管理员停用测试账号", "POST",
              f"/api/admin/accounts/{p04_account_id}/status", body={"is_active": False})
    c.check("停用账号成功", True, r.status == 200 and r.data.get("is_active") is False)
    r = c.req(p04_client, "停用后旧会话访问 /api/auth/me", "GET", "/api/auth/me")
    c.check("停用后已有会话立即失效 401", 401, r.status, key=True)
    p04_anon = Client(app, "停用账号登录尝试")
    r = c.req(p04_anon, "停用账号使用正确口令登录", "POST", "/api/auth/login",
              body={"username": p04_username, "password": NEW_PASSWORD}, csrf=False)
    c.check("停用账号登录被拒绝 403", True,
            r.status == 403 and r.code == 403
            and r.message == "账号已停用，请联系管理员", key=True,
            summary=f"HTTP {r.status}，message={r.message}")
    r = c.req(p04_anon, "停用账号登录失败后访问 /api/auth/me", "GET", "/api/auth/me")
    c.check("停用账号登录失败未建立会话", 401, r.status)
    rows = c.db(
        "核对 login_attempt 与 LOGIN 审计",
        """SELECT username_attempted, result, reason FROM login_attempt
           WHERE account_id = %s ORDER BY attempt_id DESC LIMIT 1""", (p04_account_id,),
    )
    c.check("login_attempt 记录 FAIL_LOCKED / account disabled", True,
            len(rows) == 1 and rows[0]["username_attempted"] == p04_username
            and rows[0]["result"] == "FAIL_LOCKED" and rows[0]["reason"] == "account disabled",
            key=True, summary=f"result={rows[0]['result']}，reason={rows[0]['reason']}")
    rows = c.db(
        "核对 LOGIN 审计 DENIED",
        """SELECT result, detail FROM security_audit_log
           WHERE action = 'LOGIN' AND result = 'DENIED' AND actor_account_id = %s
             AND detail LIKE %s
           ORDER BY log_id DESC LIMIT 1""", (p04_account_id, "%账号已停用%"),
    )
    c.check("LOGIN 审计记录账号停用拒绝", True, len(rows) == 1 and rows[0]["result"] == "DENIED")
    r = c.req(admin, "恢复启用测试账号", "POST",
              f"/api/admin/accounts/{p04_account_id}/status", body={"is_active": True})
    c.check("恢复启用成功", True, r.status == 200 and r.data.get("is_active") is True)
    r = c.req(p04_anon, "恢复启用后重新登录", "POST", "/api/auth/login",
              body={"username": p04_username, "password": NEW_PASSWORD}, csrf=False)
    c.check("恢复启用后可正常登录", 200, r.status, key=True)
    c.finish()

    # ---------------- S1 登录框 SQL 注入 ----------------
    c = rec.start(
        "S1", "登录框 SQL 注入",
        "未登录客户端 POST /api/auth/login，username 与 password 均为 \"' OR '1'='1\"；"
        "随后访问 /api/auth/me，并核对 login_attempt 与审计日志。",
        "登录失败返回 401 且仅提示“用户名或密码错误”，不泄露 SQL 错误或表结构、不建立会话；"
        "login_attempt 记录该注入串为未知用户名。",
    )
    s1_client = Client(app, "SQL注入尝试")
    injection = "' OR '1'='1"
    r = c.req(s1_client, "提交 SQL 注入载荷登录", "POST", "/api/auth/login",
              body={"username": injection, "password": injection}, csrf=False)
    body_text = json.dumps(r.body, ensure_ascii=False)
    leak_terms = ["SQLSTATE", "syntax", "SELECT", "FROM", "mysql", "pymysql",
                  "password_hash", "Traceback"]
    c.check("注入载荷登录失败 401 且提示用户名或密码错误", True,
            r.status == 401 and r.message == "用户名或密码错误" and r.data is None, key=True,
            summary=f"HTTP {r.status}，message={r.message}，data=null")
    c.check("响应无 SQL 错误/表结构泄露", True,
            not any(term.lower() in body_text.lower() for term in leak_terms), key=True)
    r = c.req(s1_client, "注入尝试后访问 /api/auth/me", "GET", "/api/auth/me")
    c.check("注入尝试未建立会话（/api/auth/me 返回 401）", 401, r.status)
    rows = c.db(
        "核对 login_attempt 以绑定参数记录注入串",
        """SELECT account_id, username_attempted, result, reason FROM login_attempt
           WHERE username_attempted = %s ORDER BY attempt_id DESC LIMIT 1""", (injection,),
    )
    c.check("login_attempt 记录注入串为未知用户名", True,
            len(rows) == 1 and rows[0]["account_id"] is None
            and rows[0]["username_attempted"] == injection
            and rows[0]["result"] == "FAIL_PASSWORD" and rows[0]["reason"] == "unknown username",
            key=True)
    rows = c.db(
        "核对 LOGIN 审计（未知用户失败）",
        """SELECT result, detail, actor_account_id FROM security_audit_log
           WHERE action = 'LOGIN' AND result = 'FAILED' AND detail = '登录失败：用户名不存在'
             AND actor_account_id IS NULL ORDER BY log_id DESC LIMIT 1""",
    )
    c.check("LOGIN 审计记录失败且无操作者", True, len(rows) == 1)
    c.finish()

    # ---------------- S2 篡改 URL 包裹编号 ----------------
    c = rec.start(
        "S2", "篡改 URL 中的包裹编号读取他人数据",
        "用户 test_customer_01 将自己的包裹详情 URL /api/me/parcels/<本人编号> 改为 /api/me/parcels/<他人编号>；"
        "同时请求本人包裹作为对照，并核对越权审计日志。",
        "篡改后返回 403 且不返回他人数据（无运单号/姓名/取件码），写入 PERMISSION_DENIED 越权审计；"
        "本人包裹仍可正常读取。",
    )
    own_demo = rec.query(
        "SELECT parcel_id FROM parcel WHERE customer_id = 1 ORDER BY parcel_id LIMIT 1"
    )[0]["parcel_id"]
    s2_other = rec.query(
        """SELECT p.parcel_id, p.customer_id, p.tracking_no, c.name AS customer_name
           FROM parcel AS p JOIN customer AS c ON c.customer_id = p.customer_id
           WHERE p.customer_id <> 1 AND p.status = 'WAITING'
           ORDER BY p.parcel_id ASC LIMIT 1"""
    )[0]
    r_ctrl = c.req(customer, "对照：客户甲读取本人包裹", "GET", f"/api/me/parcels/{own_demo}")
    c.check("本人包裹读取正常 200", 200, r_ctrl.status)
    r = c.req(customer, "篡改 URL 为客户乙的包裹编号", "GET",
              f"/api/me/parcels/{s2_other['parcel_id']}")
    body_text = json.dumps(r.body, ensure_ascii=False)
    c.check("篡改 URL 返回 403 且无他人数据", True,
            r.status == 403 and r.data is None
            and s2_other["tracking_no"] not in body_text
            and s2_other["customer_name"] not in body_text
            and "pickup_code" not in body_text, key=True,
            summary=f"HTTP {r.status}，message={r.message}，响应仅含错误体")
    rows = c.db(
        "核对越权审计日志",
        """SELECT log_id, action, result, actor_account_id, target_type, target_id, detail
           FROM security_audit_log
           WHERE action = 'PERMISSION_DENIED' AND actor_account_id = 1
             AND target_type = 'PARCEL' AND target_id = %s
           ORDER BY log_id DESC LIMIT 1""", (s2_other["parcel_id"],),
    )
    c.check("越权访问写入 PERMISSION_DENIED 审计", True,
            len(rows) == 1 and rows[0]["result"] == "DENIED"
            and rows[0]["actor_account_id"] == 1
            and rows[0]["target_type"] == "PARCEL"
            and rows[0]["target_id"] == s2_other["parcel_id"]
            and "他人包裹" in rows[0]["detail"], key=True)
    c.finish()

    # ---------------- S3 普通用户调用管理员基础数据接口 ----------------
    c = rec.start(
        "S3", "普通用户调用管理员基础数据接口",
        "用户 test_customer_01 携带有效会话与 CSRF 令牌调用 POST /api/admin/courier_companies "
        f"（company_name=c_cust_{ts}）与 GET /api/admin/customers。",
        "请求被 403 拒绝且基础数据未变化；security_audit_log 记录 PERMISSION_DENIED（actor=用户账号，"
        "target_type=COMPANY，detail 含请求方法与路径）。",
    )
    r = c.req(customer, "客户调用管理员新增快递公司接口", "POST",
              "/api/admin/courier_companies",
              body={"company_name": f"c_cust_{ts}", "contact_phone": "010-00000003"})
    c.check("客户调用管理员写接口被拒绝 403", True,
            r.status == 403 and r.message == "无权执行该操作", key=True,
            summary=f"POST /api/admin/courier_companies → HTTP {r.status}，message={r.message}")
    r = c.req(customer, "客户调用管理员用户列表接口", "GET", "/api/admin/customers")
    c.check("客户调用管理员查询接口被拒绝 403", 403, r.status, key=True)
    rows = c.db(
        "核对快递公司未创建",
        "SELECT COUNT(*) AS n FROM courier_company WHERE company_name = %s",
        (f"c_cust_{ts}",),
    )
    c.check("管理员基础数据未变化", 0, rows[0]["n"])
    rows = c.db(
        "核对 PERMISSION_DENIED 审计",
        """SELECT log_id, action, result, actor_account_id, target_type, detail
           FROM security_audit_log
           WHERE action = 'PERMISSION_DENIED' AND actor_account_id = 1
             AND detail LIKE '%/api/admin/%'
           ORDER BY log_id DESC LIMIT 4""",
    )
    c.check("写入 PERMISSION_DENIED 审计（target_type=COMPANY）", True,
            len(rows) >= 2
            and any(row["target_type"] == "COMPANY"
                    and "POST /api/admin/courier_companies" in row["detail"]
                    and row["result"] == "DENIED" for row in rows), key=True)
    c.finish()

    # ---------------- S4 连续 5 次错误取件码锁定 ----------------
    c = rec.start(
        "S4", "连续 5 次输入错误取件码锁定 10 分钟",
        "工作人员对无异常待取包裹连续 5 次 POST /api/parcels/<id>/pickup 提交错误取件码（与正确码不同），"
        "第 6 次提交正确取件码；核对响应、PICKUP_VERIFY_FAIL 日志、错误计数与包裹状态。",
        "前 4 次返回 422（剩余 4/3/2/1 次），第 5 次返回 422 且 remaining_attempts=0、locked_minutes=10；"
        "第 6 次即使取件码正确也返回 423 锁定提示；security_audit_log 恰有 5 条 PICKUP_VERIFY_FAIL/FAILED，"
        "包裹仍 WAITING 且无取件记录，失败计数独立于登录失败。",
    )
    p_s4 = pick_waiting_parcel(rec, used_parcels)
    slot_s4 = parcel_slot(rec, p_s4)
    code_s4 = rec.decrypt_code(p_s4)
    bad_s4 = wrong_code(code_s4)
    attempts = []
    for index in range(1, 6):
        r = c.req(staff, f"第 {index} 次提交错误取件码", "POST", f"/api/parcels/{p_s4}/pickup",
                  body={"pickup_code": bad_s4})
        attempts.append({
            "index": index, "status": r.status, "message": r.message,
            "remaining_attempts": (r.data or {}).get("remaining_attempts"),
            "locked_minutes": (r.data or {}).get("locked_minutes"),
        })
    remaining = [item["remaining_attempts"] for item in attempts]
    c.check("前 4 次 422 且剩余次数 4/3/2/1", True,
            [item["status"] for item in attempts[:4]] == [422, 422, 422, 422]
            and remaining[:4] == [4, 3, 2, 1], key=True,
            summary=f"响应序列 remaining_attempts={remaining[:4]}")
    c.check("第 5 次 422 且锁定 10 分钟（remaining_attempts=0）", True,
            attempts[4]["status"] == 422 and attempts[4]["remaining_attempts"] == 0
            and attempts[4]["locked_minutes"] == 10 and "锁定" in (attempts[4]["message"] or ""),
            key=True, summary=f"第 5 次：HTTP {attempts[4]['status']}，remaining=0，locked_minutes=10")
    r6 = c.req(staff, "第 6 次提交正确取件码（锁定期内）", "POST",
               f"/api/parcels/{p_s4}/pickup", body={"pickup_code": code_s4})
    retry_minutes = (r6.data or {}).get("retry_after_minutes")
    c.check("第 6 次即使取件码正确也被锁定 423", True,
            r6.status == 423 and r6.message and "锁定" in r6.message
            and r6.data.get("remaining_attempts") == 0
            and isinstance(r6.data.get("locked_until"), str)
            and isinstance(retry_minutes, int) and 1 <= retry_minutes <= 10, key=True,
            summary=f"HTTP {r6.status}，retry_after_minutes={retry_minutes}，message={r6.message}")
    rows = c.db(
        "核对 5 条 PICKUP_VERIFY_FAIL 日志与连续次数",
        """SELECT log_id, actor_account_id, detail, occurred_at FROM security_audit_log
           WHERE action = 'PICKUP_VERIFY_FAIL' AND result = 'FAILED'
             AND target_type = 'PARCEL' AND target_id = %s ORDER BY log_id""", (p_s4,),
    )
    streaks = [int(re.search(r"连续第 (\d+) 次", row["detail"]).group(1)) for row in rows
               if re.search(r"连续第 (\d+) 次", row["detail"])]
    c.check("security_audit_log 恰有 5 条 PICKUP_VERIFY_FAIL/FAILED（第 6 次不追加）", True,
            len(rows) == 5 and streaks == [1, 2, 3, 4, 5], key=True,
            summary=f"日志 {len(rows)} 条，连续次数 {streaks}")
    def parse_aware(text: str) -> datetime:
        moment = datetime.fromisoformat(text)
        return moment if moment.tzinfo else moment.replace(tzinfo=TZ)

    last_failed = parse_aware(rows[-1]["occurred_at"])
    locked_until_api = parse_aware(r6.data["locked_until"])
    delta_ok = abs((locked_until_api - (last_failed + timedelta(minutes=10))).total_seconds()) <= 2
    c.check("锁定截止时间 = 第 5 次失败时间 + 10 分钟", True, delta_ok)
    rows = c.db(
        "核对锁定后包裹状态与取件记录",
        """SELECT p.status,
                  (SELECT COUNT(*) FROM pickup_record AS pr WHERE pr.parcel_id = p.parcel_id)
                      AS pickup_rows
           FROM parcel AS p WHERE p.parcel_id = %s""", (p_s4,),
    )
    c.check("锁定后包裹仍 WAITING 且无取件记录", {"status": "WAITING", "pickup_rows": 0}, rows[0])
    c.check("锁定后货位仍被占用", 1, slot_waiting_count(rec, *slot_s4))
    acc = rec.query(
        "SELECT failed_attempts, locked_until FROM account WHERE account_id = %s",
        (staff_emp["account_id"],),
    )[0]
    c.check("取件核验锁定不影响工作人员的账号登录失败计数", {"failed_attempts": 0,
            "locked_until": None}, acc, key=True)
    c.finish()

    # ---------------- S7 响应与视图敏感字段检查 ----------------
    c = rec.start(
        "S7", "检查接口返回值与视图输出不泄露敏感存储字段",
        "扫描本次运行全部接口响应（JSON 键与字符串值），并额外调用基础数据列表/审计日志等接口；"
        "检查 4 个数据库视图的列名，以及客户脱敏视图样本行。",
        "所有接口响应不出现 password_hash、pickup_code_hash、pickup_code_enc、pwd_algo 字段，"
        "不出现完整 11 位手机号；视图列不含敏感存储字段，脱敏视图输出格式为 3 位+****+4 位。",
    )
    for client_obj, name, path, params in (
        (admin, "管理员查询快递公司列表", "/api/admin/courier_companies", None),
        (admin, "管理员查询区域列表", "/api/admin/storage_areas", None),
        (admin, "管理员查询货位列表", "/api/admin/storage_slots", None),
        (admin, "管理员查询用户列表", "/api/admin/customers", None),
        (admin, "管理员查询员工列表", "/api/admin/employees", None),
        (admin, "管理员查询审计日志", "/api/admin/audit_logs", {"limit": 50}),
        (admin, "管理员查询登录尝试", "/api/admin/login_attempts", {"limit": 50}),
        (staff, "工作人员查询包裹列表", "/api/parcels", {"limit": 200}),
        (staff, "工作人员查询异常列表", "/api/exceptions", {"limit": 100}),
        (staff, "工作人员查询统计-公司", "/api/statistics/companies", None),
        (staff, "工作人员查询统计-滞留", "/api/statistics/overdue", None),
    ):
        r = c.req(client_obj, name, "GET", path, params=params)
        c.check(f"{name} 返回 200", 200, r.status)

    scanned = rec.responses
    forbidden_hits: list[str] = []
    phone_hits: list[str] = []
    keys: set[str] = set()

    def walk(value, case_id: str, path: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                keys.add(key)
                if key in FORBIDDEN_RESPONSE_KEYS:
                    forbidden_hits.append(f"{case_id} {path}.{key}")
                if key in ("prev_hash", "row_hash"):
                    continue
                walk(item, case_id, f"{path}.{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, case_id, f"{path}[{index}]")
        elif isinstance(value, str) and PHONE_FULL_RE.search(value):
            phone_hits.append(f"{case_id} {path}")

    for entry in scanned:
        if entry["body"] is not None:
            walk(entry["body"], entry["case"], f"{entry['method']} {entry['path']}")

    c.check("全部接口响应未出现敏感字段（password_hash/pickup_code_hash/pickup_code_enc/pwd_algo）",
            [], forbidden_hits, key=True,
            summary=f"扫描 {len(scanned)} 个响应，敏感字段命中 0 处")
    c.check("全部接口响应字符串值未出现完整 11 位手机号", [], phone_hits, key=True,
            summary="完整手机号命中 0 处")
    c.check("响应中使用 masked_phone 脱敏字段", True, "masked_phone" in keys, key=True)

    view_rows = c.db(
        "核对 4 个视图的列名",
        """SELECT table_name AS table_name, column_name AS column_name
           FROM information_schema.columns
           WHERE table_schema = DATABASE()
             AND table_name IN ('overdue_parcels_view', 'company_parcel_statistics_view',
                                'customer_parcel_masked_view', 'security_event_statistics_view')
           ORDER BY table_name, ordinal_position""",
    )
    view_columns = sorted({row["column_name"] for row in view_rows})
    view_names = sorted({row["table_name"] for row in view_rows})
    bad_columns = sorted(set(view_columns) & FORBIDDEN_RESPONSE_KEYS)
    c.check("4 个视图均存在且列名不含敏感存储字段", True,
            len(view_names) == 4 and bad_columns == [], key=True,
            summary=f"视图 {len(view_names)} 个、共 {len(view_columns)} 列，敏感列 0 个")

    # MySQL 8 无原生 RLS：以 app_customer 最小权限账号在事务内设置 @current_customer_id
    # 后读取归属过滤视图，验证仅返回本人脱敏行。
    masked_rows = []
    app_cfg = parse_url(rec.app_dsn)
    view_conn = pymysql.connect(
        host=app_cfg["host"],
        port=app_cfg["port"],
        user="app_customer",
        password=app_cfg["password"],
        database=app_cfg["database"],
        charset="utf8mb4",
        autocommit=False,
        cursorclass=DictCursor,
    )
    try:
        with view_conn.cursor() as cur:
            cur.execute("SET SESSION time_zone = '+08:00'")
            cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute("START TRANSACTION")
            cur.execute("SET @current_customer_id = %s", (1,))
            cur.execute(
                """SELECT masked_tracking_no, masked_phone, customer_name
                   FROM customer_parcel_masked_view"""
            )
            masked_rows = [dict(row) for row in cur.fetchall()]
        view_conn.rollback()
    finally:
        view_conn.close()
    expected_own = rec.query("SELECT COUNT(*) AS n FROM parcel WHERE customer_id = 1")[0]["n"]
    masked_ok = all(
        re.fullmatch(r"\d{3}\*{4}\d{4}", row["masked_phone"])
        and re.fullmatch(r".{5}\*{4}.{0,4}", row["masked_tracking_no"])
        for row in masked_rows
    )
    c.note("客户脱敏视图样本", {
        "行数": len(masked_rows), "期望本人包裹数": expected_own,
        "示例": masked_rows[:2],
    })
    c.check("客户脱敏视图仅返回本人行且手机号/运单号已脱敏", True,
            len(masked_rows) == expected_own and masked_ok, key=True,
            summary=f"视图返回 {len(masked_rows)} 行（=本人包裹数），手机号/运单号均为脱敏格式")
    c.finish()

    return state


# ---------- 输出 ----------


def write_outputs(rec: Recorder, *, run_id: str, started_at: str, finished_at: str,
                  db_logs: list[str], mysql_version: str) -> None:
    out = rec.output_dir
    logs_dir = out / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    cases = sorted(rec.cases, key=lambda item: CASE_ORDER.index(item.case_id))
    case_dicts = [case.to_dict() for case in cases]
    passed = sum(1 for item in case_dicts if item["conclusion"] == "通过")
    failed = len(case_dicts) - passed
    summary = {
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "tester": TESTER,
        "database": rec.db_name,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "mysql": f"MySQL {mysql_version}",
        "generated_by": "scripts/run_c_app_tests.py",
        "total": len(case_dicts),
        "passed": passed,
        "failed": failed,
        "db_build_log": db_logs,
    }
    for case, data in zip(cases, case_dicts):
        case_payload = {"run_id": run_id, "database": rec.db_name, **data}
        (logs_dir / f"{case.case_id}.json").write_text(
            json.dumps(case_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    records = {"run": summary, "cases": case_dicts}
    (out / "app_test_records.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# C（杨）应用端测试记录与证据对照",
        "",
        "> 本文件由 `scripts/run_c_app_tests.py` 自动生成：在全新测试库 "
        f"`{rec.db_name}` 上重建种子与对象后，通过 Flask 应用真实路由 + 真实 MySQL 8.0 执行。",
        f"> 运行编号：`{run_id}`；测试时间：{started_at} 至 {finished_at}（Asia/Shanghai）；"
        f"测试人：{TESTER}。",
        f"> 环境：Python {summary['python']}；{summary['mysql']}；每次运行独立建库，"
        "结束后恢复仓库内 `sql/20_seed.sql`，测试结束后恢复原开发库账号授权，不修改开发库数据。",
        "> 脱敏：证据日志中的口令、CSRF 令牌、正确取件码以 `***` 或占位文本替代；"
        "不含会话 Cookie、密钥与真实个人信息；测试手机号与姓名为虚构数据。",
        "",
        "## 1. 汇总",
        "",
        f"- 用例总数：{len(case_dicts)}；通过：{passed}；未通过：{failed}。",
        "- 机器可读记录：`app_test_records.json`；逐项请求/响应/数据库核对：`logs/<用例编号>.json`；"
        "关键页面截图：`screenshots/`。",
        "- 覆盖范围：功能 F-01—F-10、事务一致性 T-03、权限 P-01—P-04、安全 S1—S4 与 S7（共 20 项）。"
        "并发 X-A/B/C、S5、S6 由 B（王）提供证据，见 `docs/B_测试记录与证据对照.md`。",
        "",
        "| 用例编号 | 输入 | 预期结果 | 实际结果 | 证据编号 / 日志 | 结论 | 测试人 / 时间 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in case_dicts:
        when = (item["finished_at"] or item["started_at"]).replace("T", " ")[:19]
        lines.append(
            "| {cid} | {inp} | {exp} | {act} | 证据 `C-{cid}`：[日志]({log}) | {concl} | {tester}<br>{when} |".format(
                cid=item["case_id"], inp=md_cell(item["input"]), exp=md_cell(item["expected"]),
                act=md_cell(item["actual"]), log=item["evidence_log"], concl=item["conclusion"],
                tester=TESTER, when=when,
            )
        )
    lines += [
        "",
        "说明：表中“证据 `C-<用例编号>`”对应 `assets/c_evidence/logs/<用例编号>.json`，"
        "内含每一步请求（方法/路径/脱敏请求体）、响应（状态码/脱敏响应体）、数据库核对 SQL 与结果、"
        "断言列表及起止时间。",
        "",
        "## 2. 关键页面截图（交组长归档与视频分镜引用）",
        "",
        "| 截图文件 | 页面内容 | 对应用例 |",
        "|---|---|---|",
        "| `screenshots/F-01_登录页.png` | 登录页（三类角色共用入口） | F-01 |",
        "| `screenshots/F-01_管理员工作台.png` | 管理员登录后的工作台总览 | F-01、F-09 |",
        "| `screenshots/F-03_入库结果与取件码.png` | 入库成功显示一次性取件码 | F-03 |",
        "| `screenshots/F-05_包裹检索与详情.png` | 多条件检索与包裹详情 | F-05 |",
        "| `screenshots/F-07_异常详情.png` | 包裹详情中的未解决异常与操作按钮 | F-07 |",
        "| `screenshots/F-07_异常列表.png` | 异常登记列表与解决入口 | F-07 |",
        "| `screenshots/F-06_取件选中包裹.png` | 取件核验选择待取包裹 | F-06 |",
        "| `screenshots/S4_取件码错误剩余次数.png` | 错误取件码提示剩余次数 | S4 |",
        "| `screenshots/F-06_取件成功货位释放.png` | 取件成功与货位释放提示 | F-06 |",
        "| `screenshots/F-08_退回列表.png` | 退回待取包裹列表 | F-08 |",
        "| `screenshots/F-09_统计分析.png` | 统计分析各表 | F-09 |",
        "| `screenshots/F-10_区域与货位维护.png` | 区域与货位启用维护 | F-10 |",
        "| `screenshots/F-02_基础数据用户维护.png` | 用户创建（学生/教职工子类） | F-02、F-10 |",
        "| `screenshots/S7_审计日志查询.png` | 管理员审计日志与哈希链校验 | F-10、S7 |",
        "| `screenshots/S7_登录尝试查询.png` | 管理员登录尝试查询 | F-10、S7 |",
        "| `screenshots/P-03_工作人员角色视图.png` | 工作人员视图（管理员菜单隐藏） | P-03 |",
        "| `screenshots/F-04_用户本人包裹页.png` | 用户本人包裹列表与取件码 | F-04 |",
        "| `screenshots/F-04_用户包裹详情.png` | 用户本人包裹详情时间线 | F-04 |",
        "",
        "> 截图为真实浏览器（Headless Chrome）访问本应用页面所得的界面证据，采集于 2026-12-16 的"
        "MySQL 8.0.40 环境（本机开发库 `campus_parcel`，应用 `127.0.0.1:5000`）；仅作页面呈现与角色可见性说明，"
        "接口与数据库契约以本次 MySQL 自动用例日志（`assets/c_evidence/logs/`）为准。",
        "",
        "## 3. S1—S7 对照（供 A 归档与 `05_STRIDE_威胁建模.md` 第 3.4 节）",
        "",
        "| 编号 | 用例 | C 应用端证据 | 说明 |",
        "|---|---|---|---|",
        "| S1 | 登录框 SQL 注入 | 证据 `C-S1`：[logs/S1.json](logs/S1.json) | 401 无 SQL 泄露，login_attempt 以参数化方式记录注入串 |",
        "| S2 | 篡改 URL 读取他人包裹 | 证据 `C-S2`：[logs/S2.json](logs/S2.json) | 403 无他人数据 + PERMISSION_DENIED 审计 |",
        "| S3 | 普通用户调用管理员接口 | 证据 `C-S3`：[logs/S3.json](logs/S3.json) | 403 + PERMISSION_DENIED 审计（target_type=COMPANY） |",
        "| S4 | 连续 5 次错误取件码 | 证据 `C-S4`：[logs/S4.json](logs/S4.json) | 5 条 PICKUP_VERIFY_FAIL 日志，第 6 次 423 锁定 |",
        "| S5 | 应用账号改删审计日志 | B 证据（`docs/B_测试记录与证据对照.md`） | 数据库权限范围，已在 B 记录通过 |",
        "| S6 | 修改日志后哈希链校验 | B 证据（`docs/B_测试记录与证据对照.md`） | 数据库范围通过；应用端校验接口见 `C-F-10` 哈希链校验有效 |",
        "| S7 | 检查接口返回值与视图输出 | 证据 `C-S7`：[logs/S7.json](logs/S7.json) | 扫描全部响应无敏感字段/完整手机号，视图列与脱敏视图核对 |",
        "",
        "## 4. 与 B（王）核对事项",
        "",
        "1. **取件完成后货位释放**：C-F-06、C-F-07、C-F-08 均核对库中该货位无 WAITING 占用且 "
        "`/api/reference/options` 的 `is_occupied=false`，与 B 的 `T-SUCCESS` 事务结果一致。",
        "2. **取件失败计数独立于登录失败**：C-T-03、C-S4 在产生取件核验失败后核对 `account.failed_attempts`、"
        "`locked_until` 与 `login_attempt` 行数均未变化；连续失败计数仅取同一包裹的 "
        "`PICKUP_VERIFY_FAIL/FAILED` 审计日志。",
        "3. **应用最小权限账号**：MySQL 8 无原生行级安全，应用按请求角色分别使用 "
        "`app_customer`/`app_staff`/`report_reader` 账号连接，`app_admin` 由 "
        "`scripts/setup_app_roles.py` 按管理员维护需要补充（`sql/60_security.sql` 仅创建前三个账号"
        "并硬编码开发库授权）；本人包裹通过视图内 `@current_customer_id` 会话变量过滤 + 后端归属校验"
        "双重控制；未改动 B 的 `sql/00—60` 逻辑脚本。",
        "4. **种子数据**：每次运行用本机 `.env` 密钥经 `scripts/generate_seed.py` 重新生成 `sql/20_seed.sql`，"
        "再按 `scripts/run_b.py` 顺序部署，结束后恢复仓库内种子文件。",
        "",
        "## 5. 本次数据库构建日志（脱敏）",
        "",
        "```text",
        *[line for block in db_logs for line in block.splitlines()],
        "```",
        "",
    ]
    (out / "应用测试记录.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="C 应用端 20 项验收测试与证据生成")
    parser.add_argument("--db-name", default="campus_parcel_c_apptest", help="独立测试库名")
    parser.add_argument("--keep-db", action="store_true", help="保留测试库（默认保留以便复查）")
    parser.add_argument("--output-dir", default=str(ROOT / "assets" / "c_evidence"))
    args = parser.parse_args()

    load_env()
    admin_dsn = os.environ.get("B_DATABASE_URL")
    app_dsn = os.environ.get("DATABASE_URL")
    if not admin_dsn or not app_dsn:
        raise RuntimeError("请在本地 .env 设置 B_DATABASE_URL 与 DATABASE_URL")
    hmac_key = bytes.fromhex(os.environ["PICKUP_CODE_HMAC_KEY"])
    aes_key = bytes.fromhex(os.environ["PICKUP_CODE_AES_KEY"])
    seed_password = os.environ["SEED_PASSWORD"]

    run_id = datetime.now(TZ).strftime("%Y%m%d-%H%M%S")
    started_at = now_iso()
    print(f"[run] {run_id} 重建测试库 {args.db_name}")
    test_admin_dsn, test_app_dsn, db_logs = build_test_database(args.db_name, admin_dsn, app_dsn)
    settings = Settings(
        database_url=test_app_dsn,
        secret_key=os.environ["SECRET_KEY"],
        hmac_key=hmac_key,
        aes_key=aes_key,
        session_cookie_secure=False,
    )
    app = create_app(settings=settings)
    admin_conn = db_connect(test_admin_dsn, autocommit=True, cursorclass=DictCursor)
    with admin_conn.cursor() as cur:
        cur.execute("SELECT VERSION() AS v")
        mysql_version = cur.fetchone()["v"]
    rec = Recorder(
        run_id=run_id, db_name=args.db_name, admin_conn=admin_conn,
        query_dsn=test_admin_dsn, app_dsn=test_app_dsn, aes_key=aes_key,
        output_dir=Path(args.output_dir),
    )
    rec.meta = {"started_at": started_at, "db_logs": db_logs}
    try:
        state = run_cases(rec, app, seed_password=seed_password, db_logs=db_logs)
        print(f"[state] inbound_parcel={state.get('inbound_parcel_id')} "
              f"student={state.get('student_username')}")
    finally:
        admin_conn.close()
        # sql/60_security.sql 会全局回收应用账号权限：测试结束后重新按原开发库授权。
        original_db = parse_url(admin_dsn)["database"]
        if original_db != args.db_name:
            restore = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "setup_app_roles.py")],
                cwd=str(ROOT), env=os.environ.copy(), capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
            restore_out = ((restore.stdout or "") + (restore.stderr or "")).strip()
            db_logs.append(f"$ python scripts/setup_app_roles.py (restore {original_db})\n"
                           f"{restore_out}")
            print(f"[db] restore dev grants exit={restore.returncode}")
    finished_at = now_iso()
    write_outputs(rec, run_id=run_id, started_at=started_at, finished_at=finished_at,
                  db_logs=db_logs, mysql_version=mysql_version)
    failed = [case.case_id for case in rec.cases if case.conclusion != "通过"]
    for case in rec.cases:
        passed_n = sum(1 for a in case.assertions if a["passed"])
        print(f"[{case.conclusion}] {case.case_id} {case.title} "
              f"({passed_n}/{len(case.assertions)} checks)")
        for assertion in case.assertions:
            if not assertion["passed"]:
                print(f"    FAIL {assertion['name']}: expected={assertion['expected']!r} "
                      f"actual={assertion['actual']!r}")
    print(f"[done] total={len(rec.cases)} failed={len(failed)} output={args.output_dir}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

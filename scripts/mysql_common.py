# -*- coding: utf-8 -*-
"""MySQL 8 版公共工具：连接、DELIMITER 感知切分、按编号部署。"""

import io, os
import pymysql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_DIR = os.path.join(ROOT, "sql")
ORDER = [
    "00_schema.sql",
    "10_constraints.sql",
    "20_seed.sql",
    "30_queries.sql",
    "40_views_indexes.sql",
    "50_transactions.sql",
    "60_security.sql",
]


from contextlib import contextmanager
from db_common import load_env, parse_url
from setup_app_roles import DB_USERS, role_user
import secrets


def connect(db=None, user=None, password=None, autocommit=True):
    load_env()
    cfg = parse_url(os.environ["B_DATABASE_URL"])
    cfg["database"] = db
    if user is not None:
        cfg.update(user=role_user(db, user), password=password)
    c = pymysql.connect(**cfg, charset="utf8mb4", autocommit=autocommit)
    with c.cursor() as cur:
        cur.execute("SET SESSION time_zone = '+08:00'")
        cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    return c


@contextmanager
def sandbox(kind):
    """只清理本次新建的随机测试库和专用账号。"""
    if kind not in ("verify", "apptest"):
        raise ValueError(kind)
    db = "parcel_" + kind + "_" + secrets.token_hex(6)
    with connect() as admin, admin.cursor() as cur:
        names = [role_user(db, role) for role in DB_USERS]
        cur.execute("SELECT COUNT(*) FROM mysql.user WHERE User IN %s", (names,))
        if cur.fetchone()[0]:
            raise RuntimeError("测试账号已存在，未修改")
        cur.execute(
            f"CREATE DATABASE `{db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
        try:
            yield db
        finally:
            for name in names:
                cur.execute(f"DROP USER IF EXISTS '{name}'@'localhost'")
            cur.execute(f"DROP DATABASE `{db}`")


def split(path):
    """按 DELIMITER 感知切分，返回语句列表（保留注释块内注释，供文档阅读）。"""
    text = io.open(path, encoding="utf-8").read()
    out, buf, delim = [], [], ";"
    for line in text.splitlines():
        s = line.strip()
        if s.upper().startswith("DELIMITER "):
            if buf and any(l.strip() and not l.strip().startswith("--") for l in buf):
                out.append("\n".join(buf))
            buf = []
            delim = s.split(None, 1)[1].strip()
            continue
        buf.append(line)
        if s.endswith(delim):
            stmt = "\n".join(buf)
            if delim != ";":
                stmt = stmt[: -len(delim)].rstrip()
            if any(
                l.strip() and not l.strip().startswith("--") for l in stmt.splitlines()
            ):
                out.append(stmt)
            buf = []
    if buf and any(l.strip() and not l.strip().startswith("--") for l in buf):
        out.append("\n".join(buf))
    return out


def deploy(db, observe=None):
    """在 sandbox 新建的空库中部署。可在建立组合索引前后采集计划。"""
    result = []
    with connect(db) as c, c.cursor() as cur:
        for f in ORDER:
            if observe and f.startswith("40_"):
                observe(cur, "before")
            for stmt in split(os.path.join(SQL_DIR, f)):
                cur.execute(stmt)
                while cur.nextset():
                    pass
            if observe and f.startswith("40_"):
                observe(cur, "after")
            result.append((f, []))
    return result

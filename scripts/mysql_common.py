# -*- coding: utf-8 -*-
"""MySQL 8 版公共工具：连接、DELIMITER 感知切分、按编号部署。"""
import io, os
import pymysql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_DIR = os.path.join(ROOT, "sql")
ORDER = ["00_schema.sql", "10_constraints.sql", "20_seed.sql", "30_queries.sql",
         "40_views_indexes.sql", "50_transactions.sql", "60_security.sql"]


def connect(db="campus_parcel", user="root", password="", autocommit=True):
    c = pymysql.connect(host="127.0.0.1", port=3306, user=user, password=password,
                        database=db, charset="utf8mb4", autocommit=autocommit)
    cur = c.cursor()
    cur.execute("SET SESSION time_zone = '+08:00'")
    cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    c.close() if False else None
    return c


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
            if any(l.strip() and not l.strip().startswith("--") for l in stmt.splitlines()):
                out.append(stmt)
            buf = []
    if buf and any(l.strip() and not l.strip().startswith("--") for l in buf):
        out.append("\n".join(buf))
    return out


def deploy(db="campus_parcel", quiet=True):
    """从空库按 00→60 部署；返回 [(文件, 错误列表)]。"""
    c = connect(None)
    cur = c.cursor()
    cur.execute("DROP DATABASE IF EXISTS `%s`" % db)
    cur.execute("CREATE DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci" % db)
    c.close()
    c = connect(db)
    cur = c.cursor()
    result = []
    for f in ORDER:
        errs = []
        for stmt in split(os.path.join(SQL_DIR, f)):
            try:
                cur.execute(stmt)
            except Exception as e:
                errs.append((str(e)[:200], stmt.strip().splitlines()[0][:100]))
        result.append((f, errs))
        if not quiet:
            print("%-28s errors=%d" % (f, len(errs)))
            for e, h in errs:
                print("   ", e, "|", h)
    c.close()
    return result


def fetch(cur, sql, args=None):
    cur.execute(sql, args)
    return cur.fetchall()

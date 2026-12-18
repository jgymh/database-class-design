"""B/C 部分脚本共用的环境读取与 MySQL 8 连接。"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import unquote, urlparse, quote
import re

import pymysql

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    """只从本地 .env 读取配置，不覆盖调用者显式设置的环境变量。"""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def parse_url(url: str) -> dict:
    """解析 mysql://user:password@host:port/database 连接串。"""
    parsed = urlparse(url)
    if parsed.scheme not in ("mysql", "mysql+pymysql"):
        raise RuntimeError("数据库连接须为 mysql://user:password@host:port/database")
    database = parsed.path.lstrip("/")
    if not parsed.hostname or not database:
        raise RuntimeError("数据库连接缺少主机或库名")
    return {
        "host": parsed.hostname,
        "port": parsed.port or 3306,
        "user": unquote(parsed.username or "root"),
        "password": unquote(parsed.password or ""),
        "database": database,
    }


def connect(
    url: str | None = None,
    *,
    autocommit: bool = False,
    database: str | None = None,
    cursorclass=pymysql.cursors.Cursor,
) -> pymysql.connections.Connection:
    """按 MySQL 连接串建立连接；默认读取 B_DATABASE_URL 或 DATABASE_URL。"""
    load_env()
    dsn = url or os.environ.get("B_DATABASE_URL", os.environ.get("DATABASE_URL"))
    if not dsn:
        raise RuntimeError("请在本地 .env 设置 B_DATABASE_URL 或 DATABASE_URL")
    cfg = parse_url(dsn)
    conn = pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=database if database is not None else cfg["database"],
        charset="utf8mb4",
        autocommit=autocommit,
        cursorclass=cursorclass,
    )
    cursor = conn.cursor()
    cursor.execute("SET SESSION time_zone = '+08:00'")
    cursor.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    cursor.close()
    return conn


def url_with_db(dsn: str, db_name: str) -> str:
    """替换 MySQL 连接串中的库名，保留账号、口令与主机端口。"""
    if not re.fullmatch(r"[A-Za-z0-9_]+", db_name):
        raise ValueError("测试库名只允许字母、数字与下划线")
    cfg = parse_url(dsn)
    return (
        f"mysql://{quote(cfg['user'], safe='')}:{quote(cfg['password'], safe='')}"
        f"@{cfg['host']}:{cfg['port']}/{db_name}"
    )

"""B 部分脚本共用的环境读取与数据库连接。"""

import os
from pathlib import Path

import psycopg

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


def connect(*, autocommit: bool = False) -> psycopg.Connection:
    """读取本地连接配置并建立 PostgreSQL 连接。"""
    load_env()
    dsn = os.environ.get("B_DATABASE_URL", os.environ.get("DATABASE_URL"))
    if not dsn:
        raise RuntimeError("请在本地 .env 设置 B_DATABASE_URL 或 DATABASE_URL")
    return psycopg.connect(dsn, autocommit=autocommit)

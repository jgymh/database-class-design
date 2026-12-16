"""应用配置：只从环境变量或本机 .env 读取，不在代码中保存密钥。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"


def load_env() -> None:
    """读取仓库根目录 .env；不覆盖调用者已显式设置的环境变量。"""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    """运行期配置；密钥为解码后的字节，不写入日志或响应。"""

    database_url: str
    secret_key: str
    hmac_key: bytes
    aes_key: bytes
    session_cookie_secure: bool = False
    session_minutes: int = 30
    host: str = "127.0.0.1"
    port: int = 5000
    login_rate_limit: int = 60
    pickup_rate_limit: int = 30


def _hex_key(name: str) -> bytes:
    raw = os.environ.get(name, "")
    try:
        data = bytes.fromhex(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} 必须为 64 位十六进制文本") from exc
    if len(data) != 32:
        raise RuntimeError(f"{name} 必须解码为 32 字节")
    return data


def load_settings() -> Settings:
    """校验并加载应用必需配置；缺失或占位值直接拒绝启动。"""
    load_env()
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url.startswith(("mysql://", "mysql+pymysql://")):
        raise RuntimeError("请在 .env 设置 DATABASE_URL（mysql:// 应用数据库连接）")
    secret_key = os.environ.get("SECRET_KEY", "")
    if len(secret_key) < 16 or "replace" in secret_key.lower():
        raise RuntimeError("SECRET_KEY 必须为至少 16 位的随机值")
    return Settings(
        database_url=database_url,
        secret_key=secret_key,
        hmac_key=_hex_key("PICKUP_CODE_HMAC_KEY"),
        aes_key=_hex_key("PICKUP_CODE_AES_KEY"),
        session_cookie_secure=os.environ.get("SESSION_COOKIE_SECURE", "false").lower()
        == "true",
        session_minutes=int(os.environ.get("SESSION_MINUTES", "30")),
        host=os.environ.get("APP_HOST", "127.0.0.1"),
        port=int(os.environ.get("APP_PORT", "5000")),
    )

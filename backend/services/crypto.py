"""取件码与口令的密码学工具：HMAC 核验、AES-GCM 展示密文、Argon2id 口令散列。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..constants import PICKUP_CODE_LENGTH, PICKUP_CODE_MIN, PICKUP_CODE_SPACE

_hasher = PasswordHasher()


def generate_pickup_code() -> str:
    """生成六位数字取件码；不写入日志。"""
    return str(PICKUP_CODE_MIN + secrets.randbelow(PICKUP_CODE_SPACE))


def pickup_code_hash(code: str, hmac_key: bytes) -> str:
    """与 scripts/generate_seed.py 一致的 HMAC-SHA256 十六进制摘要。"""
    return hmac.new(hmac_key, code.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_pickup_code(code: str, stored_hash: str, hmac_key: bytes) -> bool:
    """恒定时间比较输入码的 HMAC 与数据库摘要。"""
    return hmac.compare_digest(pickup_code_hash(code, hmac_key), stored_hash.strip())


def encrypt_pickup_code(code: str, aes_key: bytes) -> str:
    """AES-256-GCM 加密：v1: + URL-safe Base64(12 字节 nonce + 密文 + 16 字节标签)。"""
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(aes_key).encrypt(nonce, code.encode("utf-8"), None)
    return "v1:" + base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_pickup_code(token: str, aes_key: bytes) -> str:
    """解开本人页面展示用取的取件码密文。"""
    if not token.startswith("v1:"):
        raise ValueError("unsupported pickup code ciphertext version")
    raw = base64.urlsafe_b64decode(token[3:].encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    return AESGCM(aes_key).decrypt(nonce, ciphertext, None).decode("utf-8")


def is_six_digit_code(code: str) -> bool:
    """仅用于提示与校验：六位数字格式。"""
    return len(code) == PICKUP_CODE_LENGTH and code.isdigit()


def hash_password(password: str) -> str:
    """Argon2id 独立随机盐散列；pwd_algo 记为 argon2id_v1。"""
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    """校验口令；哈希损坏或口令不匹配都返回 False。"""
    try:
        return _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False

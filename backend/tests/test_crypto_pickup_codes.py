"""取件码与口令密码学工具：格式、HMAC 核验、AES-GCM 往返与 Argon2id 校验。"""

from __future__ import annotations

import pytest

from backend.services import crypto

HMAC_KEY = bytes.fromhex("11" * 32)
AES_KEY = bytes.fromhex("22" * 32)


def test_generate_pickup_code_is_six_digits():
    for _ in range(200):
        code = crypto.generate_pickup_code()
        assert crypto.is_six_digit_code(code)
        assert 100000 <= int(code) <= 999999


def test_pickup_code_hash_is_deterministic_hmac():
    first = crypto.pickup_code_hash("123456", HMAC_KEY)
    second = crypto.pickup_code_hash("123456", HMAC_KEY)
    assert first == second
    assert len(first) == 64
    assert first != crypto.pickup_code_hash("123456", bytes.fromhex("33" * 32))


def test_verify_pickup_code_accepts_match_and_rejects_mismatch():
    stored = crypto.pickup_code_hash("654321", HMAC_KEY)
    assert crypto.verify_pickup_code("654321", stored, HMAC_KEY) is True
    assert crypto.verify_pickup_code("654322", stored, HMAC_KEY) is False
    assert crypto.verify_pickup_code("654321", "  " + stored + "\n", HMAC_KEY) is True


def test_encrypt_pickup_code_roundtrip_and_random_nonce():
    first = crypto.encrypt_pickup_code("135790", AES_KEY)
    second = crypto.encrypt_pickup_code("135790", AES_KEY)
    assert first.startswith("v1:")
    assert second.startswith("v1:")
    assert first != second
    assert crypto.decrypt_pickup_code(first, AES_KEY) == "135790"
    assert crypto.decrypt_pickup_code(second, AES_KEY) == "135790"


def test_decrypt_pickup_code_rejects_unknown_version():
    with pytest.raises(ValueError):
        crypto.decrypt_pickup_code("v2:AAAA", AES_KEY)


def test_password_hash_and_verify():
    stored = crypto.hash_password("TestPass#2026")
    assert stored.startswith("$argon2id$")
    assert crypto.verify_password(stored, "TestPass#2026") is True
    assert crypto.verify_password(stored, "wrong-password") is False
    assert crypto.verify_password("not-a-hash", "TestPass#2026") is False

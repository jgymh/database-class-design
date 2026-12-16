"""滑动窗口限流器：达到上限后拒绝，窗口内互不影响。"""

from __future__ import annotations

from backend.services.rate_limit import RateLimiter


def test_rate_limiter_blocks_after_limit():
    limiter = RateLimiter()
    assert [limiter.allow("login:1.2.3.4", 3, 60) for _ in range(3)] == [True, True, True]
    assert limiter.allow("login:1.2.3.4", 3, 60) is False
    assert limiter.allow("login:5.6.7.8", 3, 60) is True


def test_rate_limiter_separates_keys():
    limiter = RateLimiter()
    assert limiter.allow("pickup:41", 5, 60) is True
    assert limiter.allow("pickup:42", 5, 60) is True
    assert limiter.allow("login:pickup:41", 5, 60) is True

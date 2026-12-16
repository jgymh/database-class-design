"""进程内滑动窗口限流：登录按 IP、取件核验按账号，超限返回 429。"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """单进程内存计数；多实例部署时应替换为共享存储。"""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        """在窗口内未达到 limit 时记录一次并返回 True。"""
        now = time.monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > window_seconds:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            return True

"""Sliding-window rate limiter (in-memory; swap the store for Redis when running several workers)."""
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request

from ..config import settings
from .auth import current_user


class SlidingWindow:
    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, int(self.window - (now - q[0])) + 1
            q.append(now)
            if len(self.hits) > 10_000:   # drop idle keys
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] >= self.window]:
                    del self.hits[k]
            return True, 0


limiters: dict[str, SlidingWindow] = {}


def reset() -> None:
    limiters.update(auth=SlidingWindow(settings.auth_rate_per_min),
                    chat=SlidingWindow(settings.chat_rate_per_min),
                    api=SlidingWindow(settings.api_rate_per_min))


reset()


def enforce(name: str, key: str) -> None:
    ok, retry = limiters[name].check(key)
    if not ok:
        raise HTTPException(429, "Too many requests. Please slow down.", headers={"Retry-After": str(retry)})


def limit_ip(name: str):
    async def dep(request: Request) -> None:
        enforce(name, request.client.host if request.client else "unknown")
    return dep


def limit_user(name: str):
    """Authenticates, then rate-limits per user id."""
    async def dep(user: dict = Depends(current_user)) -> dict:
        enforce(name, f"user:{user['id']}")
        return user
    return dep

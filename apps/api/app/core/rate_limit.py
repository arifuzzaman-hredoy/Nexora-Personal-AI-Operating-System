"""In-process rate limiting.

Single-process only — documented limitation. When the API scales past one
process (Phase 8+), this interface is replaced by a Redis-backed bucket
without touching call sites.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque

from app.core.errors import RateLimited

_WINDOW_SECONDS = 60.0
_MAX_KEYS = 10_000


class SlidingWindowLimiter:
    """Fixed-capacity sliding window counter with eviction."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check(self, key: str, limit: int, window: float = _WINDOW_SECONDS) -> None:
        now = time.monotonic()
        cutoff = now - window
        async with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                if len(self._hits) >= _MAX_KEYS:
                    self._evict_stale(cutoff)
                bucket = deque()
                self._hits[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])) + 1)
                raise RateLimited(retry_after)

            bucket.append(now)

    def _evict_stale(self, cutoff: float) -> None:
        stale = [key for key, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
        for key in stale:
            self._hits.pop(key, None)
        # Still full (all active): drop the oldest third rather than grow unbounded.
        if len(self._hits) >= _MAX_KEYS:
            for key in list(self._hits)[: _MAX_KEYS // 3]:
                self._hits.pop(key, None)

    def reset(self) -> None:
        self._hits.clear()


limiter = SlidingWindowLimiter()

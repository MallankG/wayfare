"""Per-client rate limits (fixed window). Redis-backed, so they hold across API instances and restarts.

They protect the free tiers behind the API: every chat message can start an LLM run on Groq's free quota,
and uploads and PDF renders cost storage and CPU on a 512 MB instance."""

import hashlib
import os
import time
from collections import defaultdict
from typing import Any

from fastapi import HTTPException, Request

# bucket: (requests, window seconds) per client IP
LIMITS = {
    "join": (10, 60),  # guessing room codes
    "create": (20, 3600),  # new trips and rooms
    "message": (30, 600),  # chat turns (LLM runs)
    "upload": (30, 600),  # photo upload requests (≤20 files each)
    "pdf": (20, 600),  # Chromium renders
    "edit": (120, 60),  # canvas edits, notes, votes, photo edits
}
LLM_RUNS_PER_HOUR = int(os.environ.get("LLM_RUNS_PER_HOUR", "60"))  # all chat turns, every channel together
LLM_RUNS_PER_TRIP_HOUR = int(os.environ.get("LLM_RUNS_PER_TRIP_HOUR", "20"))


class RedisLimiter:
    def __init__(self, redis: Any) -> None:
        self.r = redis

    async def hit(self, key: str, window_s: int) -> int:
        k = f"rl:{key}:{int(time.time()) // window_s}"
        async with self.r.pipeline(transaction=True) as p:  # count and TTL together: no immortal keys
            n, _ = await p.incr(k).expire(k, window_s).execute()
        return int(n)


class MemoryLimiter:
    """Tests and single-process dev."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = defaultdict(int)

    async def hit(self, key: str, window_s: int) -> int:
        k = f"{key}:{int(time.time()) // window_s}"
        self.counts[k] += 1
        return self.counts[k]


def client_id(request: Request) -> str:
    """Members are limited per member (their key can't be spoofed, and friends on one Wi-Fi don't share a budget);
    everyone else per IP."""
    key = request.headers.get("x-trip-key")
    return "m:" + hashlib.sha256(key.encode()).hexdigest()[:16] if key else client_ip(request)


def client_ip(request: Request) -> str:
    """Behind a proxy (Render, Fly, a load balancer) set TRUST_PROXY=1 so the real client IP is used. Render puts the
    client first in X-Forwarded-For. A client can forge that entry, so IP limits are a speed bump; the Groq quota is
    protected by the global LLM_RUNS_PER_HOUR cap, which no header changes."""
    if os.environ.get("TRUST_PROXY"):
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "?"


async def limit(d: dict, request: Request, bucket: str) -> None:
    n, window = LIMITS[bucket]
    if await d["limits"].hit(f"{bucket}:{client_id(request)}", window) > n:
        raise HTTPException(429, "too many requests, slow down a little", headers={"Retry-After": str(window)})

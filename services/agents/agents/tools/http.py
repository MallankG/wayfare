"""Shared HTTP client: retries, per-host concurrency limits and a response cache."""

import asyncio
import hashlib
import json
import sqlite3
import threading
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential


class Store(Protocol):
    """Where cached responses persist. SQLite in dev; the API plugs in Postgres so the cache survives restarts."""

    async def get(self, key: str) -> bytes | None: ...
    async def set(self, key: str, value: bytes, ttl: int) -> None: ...


class SqliteStore:
    """A local file. Runs off the event loop; drops expired rows every PRUNE_EVERY writes."""

    PRUNE_EVERY = 200

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS cache2 (k TEXT PRIMARY KEY, v BLOB, exp REAL)")
        self._db.execute("DROP TABLE IF EXISTS cache")  # pre-compression format
        self._lock = threading.Lock()
        self._writes = 0

    def _get(self, key: str) -> bytes | None:
        with self._lock:
            row = self._db.execute("SELECT v FROM cache2 WHERE k = ? AND exp > ?", (key, time.time())).fetchone()
        return row[0] if row else None

    def _set(self, key: str, value: bytes, ttl: int) -> None:
        with self._lock:
            self._db.execute("REPLACE INTO cache2 VALUES (?, ?, ?)", (key, value, time.time() + ttl))
            self._writes += 1
            if self._writes % self.PRUNE_EVERY == 0:
                self._db.execute("DELETE FROM cache2 WHERE exp <= ?", (time.time(),))
            self._db.commit()

    async def get(self, key: str) -> bytes | None:
        return await asyncio.to_thread(self._get, key)

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        await asyncio.to_thread(self._set, key, value, ttl)


class Cache:
    """Two layers: a small in-memory LRU (bounded by bytes) in front of a persistent Store.
    Values are zlib-compressed JSON in both: OSM and routing replies shrink ~5-10x."""

    def __init__(self, store: Store | Path | None, mem_bytes: int = 8 * 1024 * 1024) -> None:
        self.store = SqliteStore(store) if isinstance(store, Path) else store
        self.mem_bytes = mem_bytes
        self._mem: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._size = 0
        self.hits = {"memory": 0, "store": 0, "miss": 0}

    def _remember(self, key: str, blob: bytes, exp: float) -> None:
        if len(blob) > self.mem_bytes // 4:  # one huge reply mustn't flush everything else
            return
        if old := self._mem.pop(key, None):
            self._size -= len(old[1])
        self._mem[key] = (exp, blob)
        self._size += len(blob)
        while self._size > self.mem_bytes:
            _, (_, dropped) = self._mem.popitem(last=False)
            self._size -= len(dropped)

    async def get(self, key: str) -> Any | None:
        if (entry := self._mem.get(key)) and entry[0] > time.time():
            self._mem.move_to_end(key)
            self.hits["memory"] += 1
            return json.loads(zlib.decompress(entry[1]))
        blob = await self.store.get(key) if self.store else None
        if blob is None:
            self.hits["miss"] += 1
            return None
        self.hits["store"] += 1
        self._remember(key, blob, time.time() + 300)  # the store knows the real expiry; 5 min is safe for memory
        return json.loads(zlib.decompress(blob))

    async def set(self, key: str, value: Any, ttl: int) -> None:
        blob = zlib.compress(json.dumps(value).encode(), 6)
        self._remember(key, blob, time.time() + ttl)
        if self.store:
            await self.store.set(key, blob, ttl)


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 502, 503, 504)
    return isinstance(exc, httpx.TransportError | json.JSONDecodeError)


class Http:
    PER_HOST = {"overpass-api.de": 1}  # Overpass rejects parallel requests from one client

    def __init__(self, user_agent: str, cache: Cache | None, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=30, headers={"User-Agent": user_agent})
        self._cache = cache
        self._sems: dict[str, asyncio.Semaphore] = {}

    def _sem(self, url: str) -> asyncio.Semaphore:
        host = urlparse(url).hostname or ""
        if host not in self._sems:
            self._sems[host] = asyncio.Semaphore(self.PER_HOST.get(host, 4))
        return self._sems[host]

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        form: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        ttl: int = 0,
        timeout_s: float | None = None,
        accept: Callable[[Any], bool] | None = None,
    ) -> Any:
        """Return parsed JSON. `ttl` > 0 caches it (keyed by a hash of the headers, never the raw key);
        `accept` can reject a 200 reply, which is then not cached."""
        auth = hashlib.sha256(json.dumps(sorted((headers or {}).items())).encode()).hexdigest()[:12]
        key = hashlib.sha256(
            json.dumps([method, url, params, json_body, form, auth], sort_keys=True, default=str).encode()
        ).hexdigest()
        if ttl and self._cache and (hit := await self._cache.get(key)) is not None:
            return hit
        async with self._sem(url):
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(3),
                wait=wait_exponential(multiplier=1, max=8),
                retry=retry_if_exception(_retryable),
                reraise=True,
            ):
                with attempt:
                    resp = await self._client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        data=form,
                        headers=headers,
                        timeout=timeout_s or self._client.timeout,
                    )
                    resp.raise_for_status()
                    data = resp.json()
        if accept and not accept(data):
            raise ValueError(f"rejected response from {urlparse(url).hostname}")
        if ttl and self._cache:
            await self._cache.set(key, data, ttl)
        return data

    async def aclose(self) -> None:
        await self._client.aclose()

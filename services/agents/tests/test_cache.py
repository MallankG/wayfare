import secrets
import time

from agents.tools.http import Cache, SqliteStore


async def test_two_layer_cache(tmp_path):
    cache = Cache(tmp_path / "c.sqlite", mem_bytes=8000)
    big = {"elements": [{"id": i, "tags": {"name": "Museu"}} for i in range(500)]}  # ~15 KB of JSON
    await cache.set("a", big, ttl=60)
    assert await cache.get("a") == big and cache.hits["memory"] == 1  # compressed small enough to stay in memory

    pads = [secrets.token_hex(150) for _ in range(80)]  # random: doesn't compress
    for i in range(80):  # memory is bounded by bytes: old entries fall out...
        await cache.set(f"k{i}", {"n": i, "pad": pads[i]}, ttl=60)
    assert cache._size <= cache.mem_bytes and "a" not in cache._mem
    assert await cache.get("a") == big and cache.hits["store"] == 1  # ...but the persistent store still has them

    fresh = Cache(tmp_path / "c.sqlite")  # a new process (the free instance woke up): the store survives
    assert await fresh.get("k79") == {"n": 79, "pad": pads[79]}

    await cache.set("old", 1, ttl=-1)  # expired entries are never served
    cache._mem.clear()
    assert await cache.get("old") is None


async def test_sqlite_store_prunes_expired(tmp_path):
    store = SqliteStore(tmp_path / "s.sqlite")
    store.PRUNE_EVERY = 3
    await store.set("gone", b"x", ttl=-1)
    await store.set("b", b"y", ttl=60)
    await store.set("c", b"z", ttl=60)  # third write prunes
    rows = store._db.execute("SELECT k FROM cache2 ORDER BY k").fetchall()
    assert rows == [("b",), ("c",)] and time.time()

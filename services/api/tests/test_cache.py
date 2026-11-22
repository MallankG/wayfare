import time

from sqlalchemy import func, select

from api.db import HttpCache, PgStore, create_schema, make_engine
from api.storage import Storage


async def test_pg_store_survives_and_stays_bounded(tmp_path):
    engine, sessions = make_engine(f"sqlite+aiosqlite:///{tmp_path}/c.db")
    await create_schema(engine)
    store = PgStore(sessions, max_rows=3)
    store.PRUNE_EVERY = 5
    await store.set("old", b"x", ttl=-1)
    assert await store.get("old") is None  # expired: a miss
    for i in range(4):
        await store.set(f"k{i}", bytes([i]), ttl=60 + i)  # 5th write prunes: expired gone, then cap to 3 rows
    async with sessions() as s:
        keys = (await s.execute(select(HttpCache.k).order_by(HttpCache.k))).scalars().all()
    assert keys == ["k1", "k2", "k3"]  # soonest-to-expire dropped first
    assert await PgStore(sessions).get("k3") == bytes([3])  # a new process sees it

    await store.set("k3", b"new", ttl=60)  # overwrite, not a duplicate-key error
    assert await store.get("k3") == b"new"
    async with sessions() as s:
        assert await s.scalar(select(func.count()).select_from(HttpCache)) == 3
    await engine.dispose()


def test_signed_photo_links_are_reused():
    st = Storage()
    first = st.url("trips/t/photos/p/display")
    assert st.url("trips/t/photos/p/display") == first  # same link: the browser's cached copy is used
    exp, link = st._signed["trips/t/photos/p/display"]
    st._signed["trips/t/photos/p/display"] = (time.time() + 1800, link)  # under an hour left: re-signed
    assert st._signed["trips/t/photos/p/display"][0] < exp
    st.url("trips/t/photos/p/display")
    assert st._signed["trips/t/photos/p/display"][0] - time.time() > st.REUSE_WHILE

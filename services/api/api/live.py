"""Live updates for a trip: everything a connected browser should see (messages, run progress, new itinerary
versions, votes, notes, presence, typing). Redis pub/sub fans out across API instances; tests use memory."""

import asyncio
import json
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any, Protocol

PRESENCE_BEAT_S = 30
PRESENCE_TTL_S = 75  # 2.5 beats


class Broadcaster(Protocol):
    async def publish(self, trip_id: str, event: dict[str, Any]) -> None: ...
    def subscribe(self, trip_id: str) -> AsyncIterator[dict[str, Any]]: ...
    async def presence(self, trip_id: str, member: str, name: str, here: bool) -> list[dict[str, str]]: ...


class RedisBroadcaster:
    def __init__(self, redis: Any) -> None:
        self.r = redis

    async def publish(self, trip_id: str, event: dict[str, Any]) -> None:
        await self.r.publish(f"trip:{trip_id}", json.dumps(event, default=str))

    async def subscribe(self, trip_id: str) -> AsyncIterator[dict[str, Any]]:
        pubsub = self.r.pubsub()
        await pubsub.subscribe(f"trip:{trip_id}")
        try:
            async for msg in pubsub.listen():
                if msg.get("type") == "message":
                    yield json.loads(msg["data"])
        finally:
            await pubsub.unsubscribe(f"trip:{trip_id}")
            await pubsub.aclose()

    async def presence(self, trip_id: str, member: str, name: str, here: bool) -> list[dict[str, str]]:
        """Names in a hash, last heartbeat in a sorted set. Sockets beat every PRESENCE_BEAT_S; anyone silent for
        PRESENCE_TTL_S (an API instance that crashed without saying goodbye) is dropped on the next read."""
        names, beats, t = f"presence:{trip_id}", f"presence-beat:{trip_id}", time.time()
        async with self.r.pipeline(transaction=True) as p:
            if here:
                p.hset(names, member, name).zadd(beats, {member: t})
            else:
                p.hdel(names, member).zrem(beats, member)
            p.zrangebyscore(beats, 0, t - PRESENCE_TTL_S).expire(names, 86400).expire(beats, 86400)
            *_, stale, _, _ = await p.execute()
        if stale:
            await self.r.hdel(names, *stale)
            await self.r.zrem(beats, *stale)
        raw = await self.r.hgetall(names)
        return [
            {"id": (k.decode() if isinstance(k, bytes) else k), "name": (v.decode() if isinstance(v, bytes) else v)}
            for k, v in raw.items()
        ]


class MemoryBroadcaster:
    def __init__(self) -> None:
        self.queues: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self.here: dict[str, dict[str, str]] = defaultdict(dict)
        self.published: list[tuple[str, dict[str, Any]]] = []

    async def publish(self, trip_id: str, event: dict[str, Any]) -> None:
        event = json.loads(json.dumps(event, default=str))
        self.published.append((trip_id, event))
        for q in self.queues[trip_id]:
            q.put_nowait(event)

    async def subscribe(self, trip_id: str) -> AsyncIterator[dict[str, Any]]:
        q: asyncio.Queue = asyncio.Queue()
        self.queues[trip_id].append(q)
        try:
            while True:
                yield await q.get()
        finally:
            self.queues[trip_id].remove(q)

    async def presence(self, trip_id: str, member: str, name: str, here: bool) -> list[dict[str, str]]:
        if here:
            self.here[trip_id][member] = name
        else:
            self.here[trip_id].pop(member, None)
        return [{"id": k, "name": v} for k, v in self.here[trip_id].items()]

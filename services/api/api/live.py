"""Live updates for a trip: everything a connected browser should see (messages, run progress, new itinerary
versions, votes, notes, presence, typing). Redis pub/sub fans out across API instances; tests use memory."""

import asyncio
import json
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any, Protocol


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
        # shortcut: a hash with no TTL; a crashed API instance can leave a ghost until that member reconnects.
        key = f"presence:{trip_id}"
        if here:
            await self.r.hset(key, member, name)
        else:
            await self.r.hdel(key, member)
        raw = await self.r.hgetall(key)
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

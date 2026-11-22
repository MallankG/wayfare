"""Run progress events and the job queue, behind small interfaces so tests run without Redis.

Events go to a Redis list per run (`run:{id}`); SSE readers replay it from any offset, so a reconnecting browser
or a second API instance sees the same stream. No pub/sub, so no subscribe-vs-publish race.
"""

import asyncio
import json
from collections import defaultdict
from typing import Any, Protocol

EVENT_TTL_S = 900  # replay window for reconnecting browsers; keeps a 25 MB Redis from filling with itineraries
TERMINAL = {"done", "error"}


class EventLog(Protocol):
    async def add(self, run_id: str, event: dict[str, Any]) -> None: ...
    async def read(self, run_id: str, start: int) -> list[dict[str, Any]]: ...


class RedisEventLog:
    def __init__(self, redis: Any) -> None:
        self.r = redis

    async def add(self, run_id: str, event: dict[str, Any]) -> None:
        key = f"run:{run_id}"
        async with self.r.pipeline(transaction=True) as p:
            await p.rpush(key, json.dumps(event, default=str)).expire(key, EVENT_TTL_S).execute()

    async def read(self, run_id: str, start: int) -> list[dict[str, Any]]:
        return [json.loads(x) for x in await self.r.lrange(f"run:{run_id}", start, -1)]


class MemoryEventLog:
    def __init__(self) -> None:
        self.events: dict[str, list[dict[str, Any]]] = defaultdict(list)

    async def add(self, run_id: str, event: dict[str, Any]) -> None:
        self.events[run_id].append(json.loads(json.dumps(event, default=str)))

    async def read(self, run_id: str, start: int) -> list[dict[str, Any]]:
        return self.events[run_id][start:]


class Queue(Protocol):
    async def enqueue(self, job: str, **kwargs: Any) -> None: ...
    async def call(self, job: str, timeout_s: float, **kwargs: Any) -> Any: ...


class ArqQueue:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    async def enqueue(self, job: str, **kwargs: Any) -> None:
        await self.pool.enqueue_job(job, **kwargs)

    async def call(self, job: str, timeout_s: float, **kwargs: Any) -> Any:
        j = await self.pool.enqueue_job(job, **kwargs)
        return await j.result(timeout=timeout_s)


class InlineQueue:
    """Runs jobs in-process. Tests and single-process dev."""

    def __init__(self, jobs: dict[str, Any], ctx: dict[str, Any]) -> None:
        self.jobs, self.ctx, self.tasks = jobs, ctx, set[asyncio.Task]()

    async def enqueue(self, job: str, **kwargs: Any) -> None:
        task = asyncio.create_task(self.jobs[job](self.ctx, **kwargs))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def call(self, job: str, timeout_s: float, **kwargs: Any) -> Any:
        return await asyncio.wait_for(self.jobs[job](self.ctx, **kwargs), timeout_s)

"""Wayfare HTTP API. Writes need the trip edit key (`X-Trip-Key`); a share signature (`?sig=`) is read-only."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from agents.cli import load_dotenv
from agents.patch import PatchError, PatchOp, apply_op
from agents.schemas import Itinerary
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.db import (
    Export,
    ItineraryRow,
    ItineraryVersion,
    Message,
    Run,
    Settings,
    Trip,
    create_schema,
    make_engine,
    new_id,
    now,
)
from api.events import TERMINAL, ArqQueue, RedisEventLog
from api.jobs import current_itinerary, save_version, share_sig

log = logging.getLogger(__name__)
MAX_MESSAGE = 4000
ENV_FILE = Path(__file__).resolve().parents[3] / ".env"  # repo-root .env in dev; real env vars win
load_dotenv(ENV_FILE)  # before the CORS middleware reads WEB_URL below
RUN_STALE_AFTER = timedelta(minutes=15)  # > worker job_timeout: a run this old died with its worker


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Production wiring. Tests set app.state themselves and skip this (see tests/conftest.py)."""
    if getattr(app.state, "deps", None):
        yield
        return
    from agents.tools import Tools
    from arq import create_pool
    from arq.connections import RedisSettings

    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    await create_schema(engine)
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    tools = Tools()
    app.state.deps = {
        "settings": settings,
        "sessions": sessions,
        "events": RedisEventLog(pool),
        "queue": ArqQueue(pool),
        "tools": tools,
    }
    try:
        yield
    finally:
        await tools.aclose()
        await pool.aclose()
        await engine.dispose()


app = FastAPI(title="Wayfare API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("WEB_URL", "http://localhost:3000").rstrip("/")],
    allow_methods=["*"],
    allow_headers=["Content-Type", "X-Trip-Key"],
)


def deps(request: Request) -> dict[str, Any]:
    return request.app.state.deps


Deps = Annotated[dict[str, Any], Depends(deps)]


async def access(trip_id: str, d: dict, key: str | None, sig: str | None) -> Literal["edit", "view"]:
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(404, "trip not found")
    if key and hmac.compare_digest(hash_key(key), trip.key_hash):
        return "edit"
    if sig and hmac.compare_digest(sig, share_sig(d["settings"].share_secret, trip_id)):
        return "view"
    raise HTTPException(403, "missing or wrong trip key")


async def require_edit(trip_id: str, d: dict, key: str | None) -> None:
    if await access(trip_id, d, key, None) != "edit":
        raise HTTPException(403, "this link is read-only")


KeyHeader = Annotated[str | None, Header(alias="X-Trip-Key")]


@app.get("/health")
async def health() -> dict:
    return {"ok": True}


@app.post("/trips", status_code=201)
async def create_trip(d: Deps) -> dict:
    key = secrets.token_urlsafe(24)
    async with d["sessions"]() as s:
        trip = Trip(id=new_id(), key_hash=hash_key(key))
        s.add(trip)
        await s.flush()  # no ORM relationships, so insert the parent before its rows
        s.add(
            Message(
                trip_id=trip.id,
                role="assistant",
                text="Hi! Where would you like to go? Tell me the place, roughly when and for how long, "
                "and anything you love or want to avoid.",
                blocks={"quick_replies": ["Surprise me", "A long weekend in Europe", "2 weeks in Japan"]},
            )
        )
        await s.commit()
        return {"trip_id": trip.id, "key": key}


async def active_run(s, trip_id: str) -> Run | None:
    """The trip's in-flight run. Runs older than RUN_STALE_AFTER died with a worker: mark them failed, don't block."""
    runs = (
        (
            await s.execute(
                select(Run)
                .where(Run.trip_id == trip_id, Run.status.in_(("queued", "running")))
                .order_by(Run.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    cutoff = now() - RUN_STALE_AFTER
    live = None
    for r in runs:
        created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=UTC)  # SQLite drops tz
        if created < cutoff:
            r.status, r.error = "failed", "expired: no result before the job timeout"
        elif live is None:
            live = r
    return live


def itinerary_payload(row: ItineraryRow | None) -> dict | None:
    return {"id": row.id, "version": row.version, "data": row.data} if row else None


@app.get("/trips/{trip_id}")
async def get_trip(trip_id: str, d: Deps, key: KeyHeader = None, sig: str | None = None, v: int | None = None) -> dict:
    mode = await access(trip_id, d, key, sig)
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        assert trip
        msgs = (await s.execute(select(Message).where(Message.trip_id == trip_id).order_by(Message.id))).scalars()
        active = await active_run(s, trip_id)
        await s.commit()
        row = await current_itinerary(s, trip_id)
        if v is not None:  # a pinned version (the PDF renderer asks for exactly the version it caches)
            old = await s.get(ItineraryVersion, (row.id, v)) if row else None
            if row is None or old is None:
                raise HTTPException(404, "no such version")
            row = ItineraryRow(id=row.id, trip_id=trip_id, version=v, data=old.data)
        return {
            "trip": {"id": trip.id, "title": trip.title},
            "mode": mode,
            "messages": [{"id": m.id, "role": m.role, "text": m.text, **m.blocks} for m in msgs]
            if mode == "edit"
            else [],
            "active_run": active.id if active else None,
            "itinerary": itinerary_payload(row),
        }


class NewMessage(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_MESSAGE)


@app.post("/trips/{trip_id}/messages", status_code=202)
async def post_message(trip_id: str, body: NewMessage, d: Deps, key: KeyHeader = None) -> dict:
    await require_edit(trip_id, d, key)
    async with d["sessions"]() as s:
        await s.execute(select(Trip.id).where(Trip.id == trip_id).with_for_update())  # one run at a time per trip
        if await active_run(s, trip_id):
            await s.commit()
            raise HTTPException(409, "Wayfare is still working on the last message")
        s.add(Message(trip_id=trip_id, role="user", text=body.text.strip()))
        run = Run(trip_id=trip_id)
        s.add(run)
        await s.commit()
    await d["queue"].enqueue("chat_turn", trip_id=trip_id, run_id=run.id)
    return {"run_id": run.id}


@app.get("/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, d: Deps, start: int = Query(0, ge=0)) -> StreamingResponse:
    """SSE. The run id (128 random bits) is the capability; events carry no secrets."""

    async def stream() -> AsyncIterator[str]:
        offset, idle = start, 0
        while not await request.is_disconnected():
            batch = await d["events"].read(run_id, offset)
            for ev in batch:
                offset += 1
                yield f"id: {offset}\ndata: {json.dumps(ev)}\n\n"
                if ev.get("type") in TERMINAL:
                    return
            idle = 0 if batch else idle + 1
            if idle and idle % 50 == 0:
                yield ": keep-alive\n\n"
            if idle > 3000:  # ~15 min with nothing new: the run is gone
                return
            await asyncio.sleep(0.3)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


class PatchBody(BaseModel):
    base_version: int
    op: PatchOp


async def _locked_row(s, trip_id: str) -> ItineraryRow:
    row = (
        await s.execute(select(ItineraryRow).where(ItineraryRow.trip_id == trip_id).with_for_update())
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "no itinerary yet")
    return row


@app.patch("/trips/{trip_id}/itinerary")
async def patch_itinerary(trip_id: str, body: PatchBody, d: Deps, key: KeyHeader = None) -> dict:
    await require_edit(trip_id, d, key)
    async with d["sessions"]() as s:
        row = await current_itinerary(s, trip_id)
    if row is None:
        raise HTTPException(404, "no itinerary yet")
    if row.version != body.base_version:  # someone else edited first: client rebases on the current version
        raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
    try:  # routing calls happen here, outside any lock or transaction
        it = await apply_op(Itinerary.model_validate(row.data), body.op, d["tools"])
    except PatchError as e:
        raise HTTPException(422, str(e)) from e
    async with d["sessions"]() as s:
        row = await _locked_row(s, trip_id)
        if row.version != body.base_version:  # lost the race while computing
            raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
        row = await save_version(s, trip_id, it, body.op.model_dump(mode="json"), "user")
        await s.commit()
        return itinerary_payload(row) or {}


@app.get("/trips/{trip_id}/itinerary/versions")
async def versions(trip_id: str, d: Deps, key: KeyHeader = None) -> list[dict]:
    await require_edit(trip_id, d, key)
    async with d["sessions"]() as s:
        row = await current_itinerary(s, trip_id)
        if row is None:
            return []
        rows = (
            await s.execute(
                select(ItineraryVersion)
                .where(ItineraryVersion.itinerary_id == row.id)
                .order_by(ItineraryVersion.version.desc())
                .limit(100)
            )
        ).scalars()
        return [{"version": v.version, "author": v.author, "op": v.op, "created_at": v.created_at} for v in rows]


class RestoreBody(BaseModel):
    base_version: int
    version: int


@app.post("/trips/{trip_id}/itinerary/restore")
async def restore(trip_id: str, body: RestoreBody, d: Deps, key: KeyHeader = None) -> dict:
    """Undo = restore the previous version. History is append-only: a restore is a new version."""
    await require_edit(trip_id, d, key)
    async with d["sessions"]() as s:
        row = await _locked_row(s, trip_id)
        if row.version != body.base_version:
            raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
        old = await s.get(ItineraryVersion, (row.id, body.version))
        if old is None:
            raise HTTPException(404, "no such version")
        row = await save_version(
            s, trip_id, Itinerary.model_validate(old.data), {"type": "restore", "version": body.version}, "user"
        )
        await s.commit()
        return itinerary_payload(row) or {}


@app.get("/trips/{trip_id}/places")
async def search_places(
    trip_id: str, d: Deps, q: str = Query(min_length=2, max_length=100), day: int = 0, key: KeyHeader = None
) -> list[dict]:
    await require_edit(trip_id, d, key)
    async with d["sessions"]() as s:
        row = await current_itinerary(s, trip_id)
    if row is None:
        raise HTTPException(404, "no itinerary yet")
    it = Itinerary.model_validate(row.data)
    if it.context is None or not 0 <= day < len(it.context.windows):
        raise HTTPException(422, "no such day")
    city_name = it.context.windows[day].city
    needle = q.casefold()
    known = [p for p in it.context.candidates.get(city_name, []) if needle in p.name.casefold()][:4]
    found = await d["tools"].search_places(q, it.context.cities[city_name])
    seen = {p.place_id for p in known}
    return [p.model_dump(mode="json") for p in known + [p for p in found if p.place_id not in seen]][:8]


@app.get("/trips/{trip_id}/share")
async def share(trip_id: str, d: Deps, key: KeyHeader = None) -> dict:
    await require_edit(trip_id, d, key)
    sig = share_sig(d["settings"].share_secret, trip_id)
    return {"url": f"{d['settings'].web_url}/share/{trip_id}?sig={sig}", "sig": sig}


@app.get("/trips/{trip_id}/pdf")
async def pdf(trip_id: str, d: Deps, key: KeyHeader = None, sig: str | None = None) -> Response:
    await access(trip_id, d, key, sig)
    async with d["sessions"]() as s:
        row = await current_itinerary(s, trip_id)
        if row is None:
            raise HTTPException(404, "no itinerary yet")
        cached = await s.get(Export, (row.id, row.version))
        if cached is None:
            data = await d["queue"].call("render_pdf", 90, trip_id=trip_id, version=row.version)
            cached = Export(itinerary_id=row.id, version=row.version, pdf=data)
            await s.merge(cached)
            await s.commit()
    return Response(
        cached.pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="wayfare-{trip_id[:8]}.pdf"'},
    )

"""Wayfare HTTP API.

Every participant is a Member. Web members send their bearer token as `X-Trip-Key` (WebSockets: in the first
message); a share signature (`?sig=`) is read-only. Chat apps come in through signed webhooks.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from agents.cli import load_dotenv
from agents.patch import PatchError, PatchOp, apply_op
from agents.schemas import Itinerary
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text, update

from api.channels import build_channels
from api.db import (
    ItineraryRow,
    ItineraryVersion,
    LandmarkModel,
    Member,
    Message,
    PgStore,
    Photo,
    Settings,
    Template,
    Trip,
    make_engine,
    migrate,
    new_id,
    now,
)
from api.events import TERMINAL, ArqQueue, RedisEventLog
from api.feed import cards, detail, matches, shifted, start_for, sync_templates
from api.jobs import (
    active_itinerary,
    emit,
    group_key,
    itinerary_pdf_key,
    photo_quota_error,
    save_version,
    scrapbook_sig,
    share_sig,
)
from api.limits import limit
from api.live import PRESENCE_BEAT_S
from api.photos import MAX_BYTES as PHOTO_MAX_BYTES
from api.photos import TYPES as PHOTO_TYPES
from api.trips import (
    MAX_MEMBERS,
    active_run,
    addressed_in_room,
    cast_vote,
    choose_variant,
    hash_token,
    ingest,
    member_by_token,
    members_of,
    start_run,
    variants_payload,
)

log = logging.getLogger(__name__)
MAX_MESSAGE = 4000
MAX_NOTES = 20_000
ENV_FILE = Path(__file__).resolve().parents[3] / ".env"  # repo-root .env in dev; real env vars win
load_dotenv(ENV_FILE)  # before the CORS middleware reads WEB_URL below
VIEWER_EVENTS = {"itinerary", "variants", "progress", "done", "error"}  # nothing personal: no chat, names, votes
ROOM_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # 32 symbols, no 0/O/1/I look-alikes


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Production wiring. Tests set app.state.deps themselves and skip this (see tests/conftest.py)."""
    if getattr(app.state, "deps", None):
        yield
        return
    from agents.tools import Tools
    from arq import create_pool
    from arq.connections import RedisSettings

    from api.limits import RedisLimiter
    from api.live import RedisBroadcaster
    from api.storage import Storage

    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    await migrate(engine)
    await sync_templates(sessions)  # the feed's ready-made trips, from api/feed/data
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    tools = Tools(store=PgStore(sessions))  # response cache in Postgres: survives sleep, shared
    storage = Storage()
    await storage.ensure_bucket()
    app.state.deps = {
        "settings": settings,
        "sessions": sessions,
        "events": RedisEventLog(pool),
        "live": RedisBroadcaster(pool),
        "queue": ArqQueue(pool),
        "tools": tools,
        "channels": build_channels(settings),
        "storage": storage,
        "limits": RedisLimiter(pool),
    }
    worker = start_worker() if os.environ.get("RUN_WORKER", "0") not in ("", "0") else None
    try:
        yield
    finally:
        if worker:
            with suppress(asyncio.CancelledError):
                await worker.close()
        await tools.aclose()
        await pool.aclose()
        await engine.dispose()


def start_worker() -> Any:
    """RUN_WORKER=1: run the job worker inside this process. Free hosts give one small instance and no background
    workers, so the API and worker share it. Off by default: in dev and at scale they run as separate processes."""
    from arq.worker import Worker, get_kwargs

    from api.worker import WorkerSettings

    worker = Worker(**get_kwargs(WorkerSettings), handle_signals=False)  # type: ignore[arg-type]
    worker.runner = asyncio.create_task(worker.async_run())  # type: ignore[attr-defined]  # keep a reference
    return worker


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


def rate(bucket: str) -> Any:
    """Route dependency: per-IP limit from api.limits.LIMITS."""

    async def check(request: Request, d: Deps) -> None:
        await limit(d, request, bucket)

    return Depends(check)


KeyHeader = Annotated[str | None, Header(alias="X-Trip-Key")]


async def access(
    trip_id: str, d: dict, key: str | None, sig: str | None
) -> tuple[Literal["edit", "view"], Member | None]:
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        if trip is None:
            raise HTTPException(404, "trip not found")
        member = await member_by_token(s, trip_id, key)
    if member:
        return "edit", member
    if sig and hmac.compare_digest(sig, share_sig(d["settings"].share_secret, trip_id)):
        return "view", None
    raise HTTPException(403, "missing or wrong trip key")


async def require_member(trip_id: str, d: dict, key: str | None) -> Member:
    mode, member = await access(trip_id, d, key, None)
    if mode != "edit" or member is None:
        raise HTTPException(403, "this link is read-only")
    return member


def member_json(m: Member) -> dict:
    return {"id": m.id, "name": m.display_name, "role": m.role, "channel": m.channel}


@app.get("/health")
async def health() -> dict:
    """Liveness. Never touches the database, so uptime pings don't keep it busy."""
    return {"ok": True}


@app.get("/health/db", dependencies=[rate("edit")])
async def health_db(d: Deps) -> dict:
    """Touches Postgres once. A scheduled ping (see .github/workflows/keepalive.yml) keeps a free Supabase
    project from being paused after a week without database activity."""
    async with d["sessions"]() as s:
        await s.execute(text("SELECT 1"))
    return {"ok": True, "db": True}


# ---------------------------------------------------------------- trips and rooms

WELCOME = (
    "Hi! Where would you like to go? Tell me the place, roughly when and for how long, and anything you love "
    "or want to avoid."
)
ROOM_WELCOME = (
    "Welcome to your trip room! Share the code so friends can join. Everyone can tell me their budget, "
    'dates and what they love; mention @wayfare when you want me, and say "@wayfare plan" when you\'re '
    "ready for options to vote on."
)


async def _new_trip(d: dict, name: str, room: bool) -> dict:
    token = secrets.token_urlsafe(24)
    async with d["sessions"]() as s:
        trip = Trip(id=new_id(), room_code=_room_code() if room else None, code_set_at=now() if room else None)
        s.add(trip)
        await s.flush()  # no ORM relationships, so insert the parent before its rows
        s.add(Member(id=new_id(), trip_id=trip.id, display_name=name, role="organiser", token_hash=hash_token(token)))
        s.add(
            Message(
                trip_id=trip.id,
                role="assistant",
                author="Wayfare",
                text=ROOM_WELCOME if room else WELCOME,
                blocks={}
                if room
                else {"quick_replies": ["Surprise me", "A long weekend in Europe", "2 weeks in Japan"]},
            )
        )
        await s.commit()
        return {"trip_id": trip.id, "key": token, "code": trip.room_code}


def _room_code() -> str:
    raw = "".join(secrets.choice(ROOM_ALPHABET) for _ in range(6))
    return f"{raw[:3]}-{raw[3:]}"


class NewTrip(BaseModel):
    name: str = Field("You", min_length=1, max_length=40)


@app.post("/trips", status_code=201, dependencies=[rate("create")])
async def create_trip(d: Deps, body: NewTrip | None = None) -> dict:
    return await _new_trip(d, (body or NewTrip(name="You")).name.strip(), room=False)


@app.post("/rooms", status_code=201, dependencies=[rate("create")])
async def create_room(body: NewTrip, d: Deps) -> dict:
    return await _new_trip(d, body.name.strip(), room=True)


# ---------------------------------------------------------------- my trips (no accounts: keys live in the browser)


class TripKey(BaseModel):
    trip_id: str = Field(max_length=32)
    key: str = Field(max_length=100)


class MyTrips(BaseModel):
    trips: list[TripKey] = Field(max_length=50)


@app.post("/me/trips", dependencies=[rate("edit")])
async def my_trips(body: MyTrips, d: Deps) -> dict:
    """Dashboard cards for the trips this browser holds keys for, most recently active first. Wrong or revoked keys
    come back in `unknown` so the browser can forget them. Reads only the itinerary fields a card needs (JSON paths),
    never whole itineraries."""
    wanted = {hash_token(t.key): t.trip_id for t in body.trips}
    async with d["sessions"]() as s:
        pairs = (
            await s.execute(
                select(Member, Trip).join(Trip, Trip.id == Member.trip_id).where(Member.token_hash.in_(list(wanted)))
            )
        ).all()
        mine = [(m, t) for m, t in pairs if m.token_hash and wanted.get(m.token_hash) == t.id]
        ids = [t.id for _, t in mine]
        active = [t.active_itinerary_id for _, t in mine if t.active_itinerary_id]
        card_rows = await s.execute(
            select(
                ItineraryRow.id,
                ItineraryRow.data["brief"].label("brief"),
                ItineraryRow.data["total_pp"].label("total_pp"),
            ).where(ItineraryRow.id.in_(active))
        )
        cards_by_id = {r.id: r for r in card_rows}
        last = dict(
            (
                await s.execute(
                    select(Message.trip_id, func.max(Message.created_at))
                    .where(Message.trip_id.in_(ids))
                    .group_by(Message.trip_id)
                )
            ).all()
        )
        counts = dict(
            (
                await s.execute(
                    select(Member.trip_id, func.count()).where(Member.trip_id.in_(ids)).group_by(Member.trip_id)
                )
            ).all()
        )
    out = []
    for m, t in mine:
        row = cards_by_id.get(t.active_itinerary_id or "")
        brief = (json.loads(row.brief) if isinstance(row.brief, str) else row.brief) if row else None
        when = last.get(t.id) or t.created_at
        out.append(
            {
                "trip_id": t.id,
                "title": t.title,
                "room": t.room_code is not None,
                "code": t.room_code,
                "locked": t.locked,
                "you": member_json(m),
                "members": counts.get(t.id, 1),
                "voting": t.voting_run_id is not None,
                "destinations": brief.get("destinations", []) if brief else [],
                "start": brief.get("start") if brief else None,
                "end": brief.get("end") if brief else None,
                "currency": brief.get("currency") if brief else None,
                "total_pp": row.total_pp if row else None,
                "last_active": (when if when.tzinfo else when.replace(tzinfo=UTC)).isoformat(),
            }
        )
    out.sort(key=lambda c: c["last_active"], reverse=True)
    found = {c["trip_id"] for c in out}
    return {"trips": out, "unknown": [t.trip_id for t in body.trips if t.trip_id not in found]}


# ---------------------------------------------------------------- feed: ready-made trips (M6)

FEED_CACHE = {"Cache-Control": "public, max-age=300, stale-while-revalidate=3600"}  # same for everyone


@app.get("/feed")
async def feed(
    d: Deps,
    response: Response,
    q: str | None = Query(None, max_length=80),
    tag: str | None = Query(None, max_length=40),
) -> dict:
    """Cards only (no itinerary bodies), most used first, plus the tags to filter by."""
    all_cards = await cards(d["sessions"])
    response.headers.update(FEED_CACHE)
    return {
        "templates": [c for c in all_cards if matches(c, q, tag)],
        "tags": sorted({t for c in all_cards for t in c["tags"]}),
    }


@app.get("/feed/{slug}", dependencies=[rate("edit")])
async def feed_item(slug: str, d: Deps, response: Response) -> dict:
    out = await detail(d["sessions"], slug)
    if out is None:
        raise HTTPException(404, "no such trip in the feed")
    response.headers.update(FEED_CACHE)
    return out


class UseTemplate(BaseModel):
    name: str = Field("You", min_length=1, max_length=40)
    room: bool = False  # a shared room friends can join by code
    start: date | None = None  # default: three weeks out, same weekday as the template


@app.post("/feed/{slug}/use", status_code=201, dependencies=[rate("create")])
async def use_template(slug: str, body: UseTemplate, d: Deps) -> dict:
    """Copy a ready-made trip into a new trip of your own (dates moved), then edit it like any plan: on the canvas,
    or by asking Wayfare to change it."""
    today = date.today()
    if body.start and not today - timedelta(days=1) <= body.start <= today + timedelta(days=365):  # 1 day: time zones
        raise HTTPException(422, "pick a start date within the next year")
    async with d["sessions"]() as s:
        row = await s.get(Template, slug)
        if row is None:
            raise HTTPException(404, "no such trip in the feed")
        title, template = row.title, Itinerary.model_validate(row.data)
    start = body.start or start_for(template.brief.start, today)
    it = await asyncio.to_thread(shifted, template, start)  # deep copy + re-check: keep it off the event loop
    made = await _new_trip(d, body.name.strip(), room=body.room)
    async with d["sessions"]() as s:
        trip = await s.get(Trip, made["trip_id"])
        trip.title = title
        await save_version(s, trip, it, {"type": "template", "slug": slug}, "template")
        s.add(
            Message(
                trip_id=trip.id,
                role="assistant",
                author="Wayfare",
                text=f"Here's the {title} plan, moved to start {start:%a %d %b}. Change anything on the canvas, or "
                "tell me what to adjust.",
                blocks={"quick_replies": ["Make it cheaper", "Slower mornings", "Add a food tour"]},
            )
        )
        await s.execute(update(Template).where(Template.slug == slug).values(uses=Template.uses + 1))
        await s.commit()  # counted only once the trip exists
    return made  # the feed's order (use counts) catches up within its 60 s cache


class JoinRoom(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    name: str = Field(min_length=1, max_length=40)


@app.post("/rooms/join", dependencies=[rate("join")])
async def join_room(body: JoinRoom, d: Deps) -> dict:
    code = body.code.upper().replace(" ", "").replace("-", "")
    code = f"{code[:3]}-{code[3:]}"
    token = secrets.token_urlsafe(24)
    async with d["sessions"]() as s:
        trip = (await s.execute(select(Trip).where(Trip.room_code == code).with_for_update())).scalar_one_or_none()
        if trip is None:
            raise HTTPException(404, "no room with that code")
        if trip.locked:
            raise HTTPException(423, "this room is locked")
        if await _room_idle(s, trip) > ROOM_CODE_IDLE:
            raise HTTPException(410, "this code has expired; ask the organiser for a new one")
        if len(await members_of(s, trip.id)) >= MAX_MEMBERS:
            raise HTTPException(409, "this room is full")
        member = Member(id=new_id(), trip_id=trip.id, display_name=body.name.strip(), token_hash=hash_token(token))
        s.add(member)
        await s.commit()
    await emit(d, trip.id, None, {"type": "member", "member": member_json(member)})
    return {"trip_id": trip.id, "key": token}


@app.post("/trips/{trip_id}/code", dependencies=[rate("edit")])
async def rotate_code(trip_id: str, d: Deps, key: KeyHeader = None) -> dict:
    await _organiser(trip_id, d, key, "change the code")
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        assert trip
        trip.room_code, trip.code_set_at = _room_code(), now()
        await s.commit()
        return {"code": trip.room_code}


ROOM_CODE_IDLE = timedelta(days=30)  # PRD 5.6: codes expire after 30 days without activity


async def _room_idle(s: Any, trip: Trip) -> timedelta:
    """Time since the room last saw activity: a message, or the code being created or rotated."""
    last = await s.scalar(select(func.max(Message.created_at)).where(Message.trip_id == trip.id))
    times = [t if t.tzinfo else t.replace(tzinfo=UTC) for t in (last, trip.code_set_at, trip.created_at) if t]
    return now() - max(times)


async def _organiser(trip_id: str, d: dict, key: str | None, action: str) -> Member:
    member = await require_member(trip_id, d, key)
    if member.role != "organiser":
        raise HTTPException(403, f"only the organiser can {action}")
    return member


@app.delete("/trips/{trip_id}/members/{member_id}", dependencies=[rate("edit")])
async def remove_member(trip_id: str, member_id: str, d: Deps, key: KeyHeader = None) -> dict:
    """The organiser removes someone: their key stops working and their open socket is closed. Their messages
    stay (with the name they posted under); their votes go."""
    me = await _organiser(trip_id, d, key, "remove people")
    if member_id == me.id:
        raise HTTPException(409, "the organiser can't remove themselves")
    async with d["sessions"]() as s:
        member = await s.get(Member, member_id)
        if member is None or member.trip_id != trip_id:
            raise HTTPException(404, "no such member")
        await s.delete(member)
        await s.commit()
    await emit(d, trip_id, None, {"type": "member_removed", "member_id": member_id})
    return {"ok": True}


class LockBody(BaseModel):
    locked: bool


@app.put("/trips/{trip_id}/lock", dependencies=[rate("edit")])
async def lock_room(trip_id: str, body: LockBody, d: Deps, key: KeyHeader = None) -> dict:
    """A locked room keeps its members and chat but turns away new joins."""
    await _organiser(trip_id, d, key, "lock the room")
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        assert trip
        trip.locked = body.locked
        await s.commit()
    await emit(d, trip_id, None, {"type": "room", "locked": body.locked})
    return {"locked": body.locked}


def itinerary_payload(row: ItineraryRow | None) -> dict | None:
    return {"id": row.id, "version": row.version, "label": row.label, "data": row.data} if row else None


@app.get("/trips/{trip_id}")
async def get_trip(trip_id: str, d: Deps, key: KeyHeader = None, sig: str | None = None, v: int | None = None) -> dict:
    mode, me = await access(trip_id, d, key, sig)
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        assert trip
        msgs = (await s.execute(select(Message).where(Message.trip_id == trip_id).order_by(Message.id))).scalars()
        active = await active_run(s, trip_id)
        await s.commit()
        row = await active_itinerary(s, trip)
        if v is not None:  # a pinned version (the PDF renderer asks for exactly the version it caches)
            old = await s.get(ItineraryVersion, (row.id, v)) if row else None
            if row is None or old is None:
                raise HTTPException(404, "no such version")
            row = ItineraryRow(id=row.id, trip_id=trip_id, label=row.label, version=v, data=old.data)
        edit = mode == "edit"
        return {
            "trip": {
                "id": trip.id,
                "title": trip.title,
                "code": trip.room_code if edit else None,
                "locked": trip.locked,
                "channel": trip.channel,
            },
            "mode": mode,
            "me": member_json(me) if me else None,
            "members": [member_json(m) for m in await members_of(s, trip_id)] if edit else [],
            "messages": [
                {"id": m.id, "role": m.role, "author": m.author, "member_id": m.member_id, "text": m.text, **m.blocks}
                for m in msgs
            ]
            if edit
            else [],
            "active_run": active.id if active else None,
            "itinerary": itinerary_payload(row),
            "variants": await variants_payload(s, trip),
            "notes": {"text": trip.notes, "version": trip.notes_version},
        }


class NewMessage(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_MESSAGE)


@app.post("/trips/{trip_id}/messages", status_code=202, dependencies=[rate("message")])
async def post_message(trip_id: str, body: NewMessage, d: Deps, key: KeyHeader = None) -> dict:
    member = await require_member(trip_id, d, key)
    async with d["sessions"]() as s:
        count = len(await members_of(s, trip_id))
        addressed = addressed_in_room(body.text, count)
        msg = Message(
            trip_id=trip_id,
            member_id=member.id,
            author=member.display_name,
            role="user",
            text=body.text.strip(),
            blocks={"addressed": addressed},
        )
        s.add(msg)
        await s.commit()
    await emit(
        d,
        trip_id,
        None,
        {
            "type": "message",
            "id": msg.id,
            "role": "user",
            "author": member.display_name,
            "member_id": member.id,
            "text": msg.text,
        },
    )
    if not addressed:
        return {"run_id": None}
    return {"run_id": await start_run(d, trip_id)}  # None if a run started meanwhile: it answers this as a follow-up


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


# ---------------------------------------------------------------- live room socket


@app.websocket("/trips/{trip_id}/ws")
async def room_socket(ws: WebSocket, trip_id: str) -> None:
    """First message authenticates ({"token": …} or {"sig": …}), so tokens never appear in URLs or proxy logs.
    Share-link viewers get canvas updates only: no chat, names, votes or presence."""
    d = ws.app.state.deps
    await ws.accept()
    try:
        hello = json.loads(await asyncio.wait_for(ws.receive_text(), 10))
        mode, me = await access(trip_id, d, hello.get("token"), hello.get("sig"))
    except (TimeoutError, ValueError, HTTPException, WebSocketDisconnect):
        await ws.close(code=4401)
        return
    live = d["live"]
    member = me if mode == "edit" else None
    if member:
        present = await live.presence(trip_id, member.id, member.display_name, True)
        await live.publish(trip_id, {"type": "presence", "members": present})

    async def forward() -> None:
        async for ev in live.subscribe(trip_id):
            if member and ev.get("type") == "member_removed" and ev.get("member_id") == member.id:
                await ws.close(code=4403)  # removed by the organiser: stop receiving the room at once
                return
            if member or ev.get("type") in VIEWER_EVENTS:
                await ws.send_text(json.dumps(ev, default=str))

    async def heartbeat() -> None:
        """Keep this member's presence fresh, and tell the room when a crashed instance's ghosts expire."""
        assert member
        seen = {m["id"] for m in present}
        while True:
            await asyncio.sleep(PRESENCE_BEAT_S)
            now_present = await live.presence(trip_id, member.id, member.display_name, True)
            if {m["id"] for m in now_present} != seen:
                seen = {m["id"] for m in now_present}
                await live.publish(trip_id, {"type": "presence", "members": now_present})

    pump = asyncio.create_task(forward())
    beat = asyncio.create_task(heartbeat()) if member else None
    try:
        if member:
            await ws.send_text(json.dumps({"type": "presence", "members": present}))
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "typing" and member:
                await live.publish(trip_id, {"type": "typing", "member_id": member.id, "name": member.display_name})
    except (WebSocketDisconnect, ValueError, RuntimeError):  # RuntimeError: we closed it (member removed)
        pass
    finally:
        for task in (pump, beat):
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task
        if member:
            present = await live.presence(trip_id, member.id, member.display_name, False)
            await live.publish(trip_id, {"type": "presence", "members": present})


# ---------------------------------------------------------------- variants, notes


@app.post("/trips/{trip_id}/variants/{itinerary_id}/vote", dependencies=[rate("edit")])
async def vote(trip_id: str, itinerary_id: str, d: Deps, key: KeyHeader = None) -> dict:
    member = await require_member(trip_id, d, key)
    try:
        return {"variants": await cast_vote(d, trip_id, member.id, itinerary_id)}
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@app.post("/trips/{trip_id}/variants/{itinerary_id}/choose", dependencies=[rate("edit")])
async def choose(trip_id: str, itinerary_id: str, d: Deps, key: KeyHeader = None) -> dict:
    member = await require_member(trip_id, d, key)
    if member.role != "organiser":
        raise HTTPException(403, "only the organiser can pick without a vote")
    await choose_variant(d, trip_id, itinerary_id, f"picked by {member.display_name}")
    return {"ok": True}


class NotesBody(BaseModel):
    base_version: int
    text: str = Field(max_length=MAX_NOTES)


@app.put("/trips/{trip_id}/notes", dependencies=[rate("edit")])
async def put_notes(trip_id: str, body: NotesBody, d: Deps, key: KeyHeader = None) -> dict:
    """The shared trip doc. Compare-and-swap on a version; the losing writer gets the latest text to merge."""
    member = await require_member(trip_id, d, key)
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id, with_for_update=True)
        assert trip
        if trip.notes_version != body.base_version:
            raise HTTPException(409, detail={"text": trip.notes, "version": trip.notes_version})
        trip.notes, trip.notes_version = body.text, trip.notes_version + 1
        await s.commit()
        out = {"text": trip.notes, "version": trip.notes_version}
    await emit(d, trip_id, None, {"type": "notes", **out, "by": member.display_name})
    return out


# ---------------------------------------------------------------- canvas


class PatchBody(BaseModel):
    base_version: int
    op: PatchOp


async def _active(d: dict, trip_id: str, lock: bool = False) -> tuple[Any, Trip, ItineraryRow]:
    s = d["sessions"]()
    trip = await s.get(Trip, trip_id)
    row = await active_itinerary(s, trip, lock=lock) if trip else None
    if row is None:
        await s.close()
        raise HTTPException(404, "no chosen itinerary yet")
    return s, trip, row


@app.patch("/trips/{trip_id}/itinerary", dependencies=[rate("edit")])
async def patch_itinerary(trip_id: str, body: PatchBody, d: Deps, key: KeyHeader = None) -> dict:
    await require_member(trip_id, d, key)
    s, _, row = await _active(d, trip_id)
    await s.close()
    if row.version != body.base_version:  # someone else edited first: client rebases on the current version
        raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
    try:  # routing calls happen here, outside any lock or transaction
        it = await apply_op(Itinerary.model_validate(row.data), body.op, d["tools"])
    except PatchError as e:
        raise HTTPException(422, str(e)) from e
    s, trip, row = await _active(d, trip_id, lock=True)
    async with s:
        if row.version != body.base_version:  # lost the race while computing
            raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
        row = await save_version(s, trip, it, body.op.model_dump(mode="json"), "user")
        await s.commit()
        out = itinerary_payload(row) or {}
    await emit(d, trip_id, None, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
    return out


@app.get("/trips/{trip_id}/itinerary/versions")
async def versions(trip_id: str, d: Deps, key: KeyHeader = None) -> list[dict]:
    await require_member(trip_id, d, key)
    s, _, row = await _active(d, trip_id)
    async with s:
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


@app.post("/trips/{trip_id}/itinerary/restore", dependencies=[rate("edit")])
async def restore(trip_id: str, body: RestoreBody, d: Deps, key: KeyHeader = None) -> dict:
    """Undo = restore an earlier version. History is append-only: a restore is a new version."""
    await require_member(trip_id, d, key)
    s, trip, row = await _active(d, trip_id, lock=True)
    async with s:
        if row.version != body.base_version:
            raise HTTPException(409, detail={"message": "itinerary changed", "itinerary": itinerary_payload(row)})
        old = await s.get(ItineraryVersion, (row.id, body.version))
        if old is None:
            raise HTTPException(404, "no such version")
        row = await save_version(
            s, trip, Itinerary.model_validate(old.data), {"type": "restore", "version": body.version}, "user"
        )
        await s.commit()
        out = itinerary_payload(row) or {}
    await emit(d, trip_id, None, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
    return out


@app.get("/trips/{trip_id}/places", dependencies=[rate("edit")])
async def search_places(
    trip_id: str, d: Deps, q: str = Query(min_length=2, max_length=100), day: int = 0, key: KeyHeader = None
) -> list[dict]:
    await require_member(trip_id, d, key)
    s, _, row = await _active(d, trip_id)
    await s.close()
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
    await require_member(trip_id, d, key)
    sig = share_sig(d["settings"].share_secret, trip_id)
    return {"url": f"{d['settings'].web_url}/share/{trip_id}?sig={sig}", "sig": sig}


@app.get("/trips/{trip_id}/pdf", dependencies=[rate("pdf")])
async def pdf(trip_id: str, d: Deps, key: KeyHeader = None, sig: str | None = None) -> Response:
    await access(trip_id, d, key, sig)
    s, _, row = await _active(d, trip_id)
    async with s:
        itinerary_id, version = row.id, row.version
    prefix, name = itinerary_pdf_key(itinerary_id, version)
    key_ = f"{prefix}/{name}.pdf"
    if not await d["storage"].exists(key_):  # rendered before (by any instance): no worker round trip
        key_ = await d["queue"].call("itinerary_pdf", 90, trip_id=trip_id, itinerary_id=itinerary_id, version=version)
    return Response(
        await d["storage"].get(key_),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="wayfare-{trip_id[:8]}.pdf"'},
    )


# ---------------------------------------------------------------- chat-app webhooks


_background: set[asyncio.Task] = set()


def _check(expected: str, given: str | None) -> None:
    if not expected or not given or not hmac.compare_digest(expected, given):
        raise HTTPException(401, "bad webhook secret")


async def _ingest(d: dict, channel: str, body: dict) -> dict:
    adapter = d["channels"].get(channel)
    if adapter is None:
        raise HTTPException(404, f"{channel} is not configured")
    ev = adapter.parse(body)
    if (cq := body.get("callback_query")) and hasattr(adapter, "answer_callback"):
        _background.add(task := asyncio.create_task(adapter.answer_callback(cq["id"])))  # stop the button spinner
        task.add_done_callback(_background.discard)
    if ev is not None:
        await ingest(d, ev)
    return {"ok": True}


@app.post("/webhooks/telegram")
async def telegram_webhook(
    request: Request, d: Deps, secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None
) -> dict:
    _check(d["settings"].telegram_secret, secret)
    return await _ingest(d, "telegram", await request.json())


@app.post("/webhooks/discord")
async def discord_webhook(
    request: Request, d: Deps, secret: Annotated[str | None, Header(alias="X-Wayfare-Gateway-Secret")] = None
) -> dict:
    _check(d["settings"].discord_secret, secret)
    return await _ingest(d, "discord", await request.json())


@app.post("/webhooks/imessage/{secret}")
async def imessage_webhook(secret: str, request: Request, d: Deps) -> dict:
    _check(d["settings"].imessage_secret, secret)  # BlueBubbles can't sign requests: the secret is in the URL path
    return await _ingest(d, "imessage", await request.json())


# ---------------------------------------------------------------- scrapbook

MAX_PHOTOS_PER_UPLOAD = 20


@app.post("/trips/{trip_id}/photos", status_code=202, dependencies=[rate("upload")])
async def upload_photos(trip_id: str, d: Deps, files: list[UploadFile], key: KeyHeader = None) -> dict:
    """Photos go through the API (not presigned PUTs) so any free S3-compatible store works without CORS setup."""
    member = await require_member(trip_id, d, key)
    if not 1 <= len(files) <= MAX_PHOTOS_PER_UPLOAD:
        raise HTTPException(422, f"send 1-{MAX_PHOTOS_PER_UPLOAD} photos at a time")
    async with d["sessions"]() as s:
        if err := await photo_quota_error(s, trip_id, len(files)):
            raise HTTPException(507, err)
    ids = []
    for f in files:
        heic = (f.filename or "").lower().endswith((".heic", ".heif"))  # browsers often send no type for these
        if (f.content_type or "") not in PHOTO_TYPES and not heic:
            raise HTTPException(415, f"{f.filename}: only JPEG, PNG, WebP or HEIC photos")
        data = await f.read(PHOTO_MAX_BYTES + 1)
        if len(data) > PHOTO_MAX_BYTES:
            raise HTTPException(413, f"{f.filename} is larger than 25 MB")
        photo_id = new_id()
        photo = Photo(
            id=photo_id,
            trip_id=trip_id,
            member_id=member.id,
            author=member.display_name,
            original_key=f"trips/{trip_id}/photos/{photo_id}/original",
        )
        await d["storage"].put(photo.original_key, data, f.content_type or "application/octet-stream")
        async with d["sessions"]() as s:
            s.add(photo)
            await s.commit()
        await d["queue"].enqueue("process_photo", photo_id=photo_id)
        ids.append(photo_id)
    await emit(d, trip_id, None, {"type": "photos"})
    return {"photo_ids": ids}


@app.get("/trips/{trip_id}/scrapbook")
async def scrapbook(trip_id: str, d: Deps, key: KeyHeader = None, psig: str | None = None) -> dict:
    """Photos grouped by place for the 3D map, plus the unplaced tray. Private to the trip's members
    (and to the PDF renderer, which carries a scrapbook-only signature)."""
    if psig and hmac.compare_digest(psig, scrapbook_sig(d["settings"].share_secret, trip_id)):
        member = Member(id="renderer", trip_id=trip_id, display_name="", role="member")
    else:
        member = await require_member(trip_id, d, key)
    storage = d["storage"]
    async with d["sessions"]() as s:
        photos = (
            (await s.execute(select(Photo).where(Photo.trip_id == trip_id).order_by(Photo.taken_at, Photo.created_at)))
            .scalars()
            .all()
        )
        place_ids = {p.place_id or group_key(p.lat, p.lng) for p in photos if p.lat is not None and p.lng is not None}
        models = (
            {
                m.place_id: m
                for m in (
                    await s.execute(
                        select(LandmarkModel).where(
                            LandmarkModel.place_id.in_(place_ids), LandmarkModel.source == "3dmr"
                        )
                    )
                ).scalars()
            }
            if place_ids
            else {}
        )

    def card(p: Photo) -> dict:
        return {
            "id": p.id,
            "by": p.author,
            "mine": p.member_id == member.id,
            "caption": p.caption,
            "taken_at": p.taken_at,
            "status": p.status,
            "error": p.error,
            "thumb": storage.url(p.thumb_key) if p.thumb_key else None,
            "url": storage.url(p.display_key) if p.display_key else None,
        }

    places: dict[str, dict] = {}
    unplaced, pending = [], []
    for p in photos:
        if p.status != "ready":
            pending.append(card(p))
            continue
        if p.lat is None or p.lng is None:
            unplaced.append(card(p))
            continue
        group = p.place_id or group_key(p.lat, p.lng)
        if group not in places:
            m = models.get(group)
            places[group] = {
                "key": group,
                "place_id": p.place_id,
                "name": p.place_name or (m.title if m and m.title else "Pinned photo"),
                "lat": p.lat,
                "lng": p.lng,
                "photos": [],
                "model": {
                    "url": f"/landmarks/{m.model_id}.glb",
                    "lat": m.lat,
                    "lng": m.lng,
                    "title": m.title,
                    "attribution": m.attribution,
                }
                if m
                else None,
            }
        places[group]["photos"].append(card(p))
    return {"places": list(places.values()), "unplaced": unplaced, "pending": pending}


class PhotoEdit(BaseModel):
    caption: str | None = Field(None, max_length=500)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    place_id: str | None = Field(None, max_length=64)


async def _own_photo(d: dict, trip_id: str, photo_id: str, member: Member) -> Photo:
    async with d["sessions"]() as s:
        photo = await s.get(Photo, photo_id)
    if photo is None or photo.trip_id != trip_id:
        raise HTTPException(404, "no such photo")
    if photo.member_id != member.id and member.role != "organiser":
        raise HTTPException(403, "only whoever added the photo (or the organiser) can change it")
    return photo


@app.patch("/trips/{trip_id}/photos/{photo_id}", dependencies=[rate("edit")])
async def edit_photo(trip_id: str, photo_id: str, body: PhotoEdit, d: Deps, key: KeyHeader = None) -> dict:
    """Caption, or a manual pin: onto one of the trip's places (snaps to it) or onto a map spot."""
    member = await require_member(trip_id, d, key)
    await _own_photo(d, trip_id, photo_id, member)
    known = None
    if body.place_id:
        async with d["sessions"]() as s:
            trip = await s.get(Trip, trip_id)
            row = await active_itinerary(s, trip) if trip else None
        it = Itinerary.model_validate(row.data) if row else None
        pool = [sl.place for day in (it.days if it else []) for sl in day.slots if sl.place]
        pool += [p for ps in (it.context.candidates.values() if it and it.context else []) for p in ps]
        known = next((p for p in pool if p.place_id == body.place_id), None)
        if known is None:
            raise HTTPException(422, "that place isn't part of this trip")
    async with d["sessions"]() as s:
        p = await s.get(Photo, photo_id)
        assert p
        if body.caption is not None:
            p.caption = body.caption.strip()
        if known:
            p.lat, p.lng, p.place_id, p.place_name, p.placed_by = (
                known.lat,
                known.lng,
                known.place_id,
                known.name,
                "manual",
            )
        elif body.lat is not None and body.lng is not None:
            p.lat, p.lng, p.place_id, p.place_name, p.placed_by = (
                round(body.lat, 4),
                round(body.lng, 4),
                None,
                None,
                "manual",
            )
        await s.commit()
    if known:
        await d["queue"].enqueue("landmark_for", place_id=known.place_id, lat=known.lat, lng=known.lng)
    await emit(d, trip_id, None, {"type": "photos"})
    return {"ok": True}


@app.delete("/trips/{trip_id}/photos/{photo_id}", dependencies=[rate("edit")])
async def delete_photo(trip_id: str, photo_id: str, d: Deps, key: KeyHeader = None) -> dict:
    member = await require_member(trip_id, d, key)
    photo = await _own_photo(d, trip_id, photo_id, member)
    await d["storage"].delete(photo.original_key, photo.display_key or "", photo.thumb_key or "")
    async with d["sessions"]() as s:
        await s.delete(await s.get(Photo, photo_id))
        await s.commit()
    await emit(d, trip_id, None, {"type": "photos"})
    return {"ok": True}


@app.get("/landmarks/{model_id}.glb")
async def landmark_model(model_id: str, d: Deps) -> Response:
    """Openly licensed 3DMR models, served from our copy (no CORS setup on the bucket, no load on 3dmr.eu)."""
    if not model_id.isdigit():
        raise HTTPException(404, "no such model")
    try:
        data = await d["storage"].get(f"landmarks/3dmr-{model_id}.glb")
    except Exception as e:
        raise HTTPException(404, "no such model") from e
    return Response(
        data, media_type="model/gltf-binary", headers={"Cache-Control": "public, max-age=31536000, immutable"}
    )


_render_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one render per trip per instance


@app.get("/trips/{trip_id}/scrapbook.pdf", dependencies=[rate("pdf")])
async def scrapbook_pdf(trip_id: str, d: Deps, key: KeyHeader = None) -> Response:
    await require_member(trip_id, d, key)
    async with d["sessions"]() as s:
        rows = (
            await s.execute(
                select(Photo.id, Photo.caption, Photo.place_id, Photo.status)
                .where(Photo.trip_id == trip_id)
                .order_by(Photo.id)
            )
        ).all()
    fingerprint = hashlib.sha256(json.dumps([list(r) for r in rows]).encode()).hexdigest()[:32]
    key_ = f"exports/scrapbook/{trip_id}/{fingerprint}.pdf"
    if not await d["storage"].exists(key_):
        async with _render_locks[trip_id]:  # repeat clicks wait for the render in flight
            if not await d["storage"].exists(key_):
                key_ = await d["queue"].call("scrapbook_pdf", 120, trip_id=trip_id, fingerprint=fingerprint)
    data = await d["storage"].get(key_)
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="wayfare-scrapbook-{trip_id[:8]}.pdf"'},
    )

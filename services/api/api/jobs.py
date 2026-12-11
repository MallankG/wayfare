"""Worker jobs. `ctx` (arq's job context): sessions, events, live, tools, llm, settings, channels, render_pdf."""

import asyncio
import hashlib
import hmac
import logging
import os
import time
from typing import Any

from agents.concierge import concierge_turn
from agents.graph import build_graph, build_refine_graph
from agents.group import GroupConflict, build_group_graph, variant_order
from agents.nodes import state_from
from agents.schemas import Itinerary
from groq import RateLimitError
from sqlalchemy import delete, func, select

from api.channels import Outbound
from api.db import ItineraryRow, ItineraryVersion, LandmarkModel, Member, Message, Photo, Poll, Run, Trip, new_id
from api.limits import LLM_RUNS_PER_HOUR, LLM_RUNS_PER_TRIP_HOUR
from api.photos import MAX_BYTES, BadImage, find_landmark_model, model_credit, place_photo, process

log = logging.getLogger(__name__)
# One memory-heavy job at a time per process: a headless Chromium (~150-300 MB) or a full-size photo decode (up to
# ~150 MB). Two at once is what pushes a 512 MB instance over; light jobs (chat turns, lookups) aren't gated.
HEAVY = asyncio.Semaphore(1)
KEEP_VERSIONS = 50  # itinerary history per itinerary (undo depth)
MAX_PHOTOS_PER_TRIP = int(os.environ.get("MAX_PHOTOS_PER_TRIP", "200"))
MAX_PHOTOS_TOTAL = int(os.environ.get("MAX_PHOTOS_TOTAL", "2500"))  # ~450 KB each (display + thumb): ~1 GB


class OverCapacity(RuntimeError):
    """The deployment's own hourly cap on LLM runs, which keeps it inside the Groq free tier."""


def share_sig(secret: str, trip_id: str) -> str:
    return hmac.new(secret.encode(), trip_id.encode(), hashlib.sha256).hexdigest()[:32]


def scrapbook_sig(secret: str, trip_id: str) -> str:
    """Only for the PDF renderer: scrapbooks are private, so the public share signature doesn't open them."""
    return share_sig(secret, f"scrapbook:{trip_id}")


def share_url(settings: Any, trip_id: str) -> str:
    return f"{settings.web_url}/share/{trip_id}?sig={share_sig(settings.share_secret, trip_id)}"


async def active_itinerary(session: Any, trip: Trip, lock: bool = False) -> ItineraryRow | None:
    if not trip.active_itinerary_id:
        return None
    q = select(ItineraryRow).where(ItineraryRow.id == trip.active_itinerary_id)
    return (await session.execute(q.with_for_update() if lock else q)).scalar_one_or_none()


async def save_version(session: Any, trip: Trip, it: Itinerary, op: dict, author: str) -> ItineraryRow:
    """A new version of the trip's active itinerary (or its first one). Locks the row: version numbers stay serial."""
    data = it.model_dump(mode="json")
    row = await active_itinerary(session, trip, lock=True)
    if row is None:
        row = ItineraryRow(trip_id=trip.id, label=it.brief.label, version=1, data=data)
        session.add(row)
        await session.flush()
        trip.active_itinerary_id = row.id
    else:
        row.version += 1
        row.data = data
    session.add(ItineraryVersion(itinerary_id=row.id, version=row.version, data=data, op=op, author=author))
    if row.version > KEEP_VERSIONS:  # bounded history: every canvas drag is a version, and free Postgres is 0.5 GB
        await session.execute(
            delete(ItineraryVersion).where(
                ItineraryVersion.itinerary_id == row.id, ItineraryVersion.version <= row.version - KEEP_VERSIONS
            )
        )
    return row


async def photo_quota_error(session: Any, trip_id: str, adding: int) -> str | None:
    """Free object storage is 1-10 GB: cap photos per trip and in total. None when there's room."""
    per_trip = await session.scalar(select(func.count()).select_from(Photo).where(Photo.trip_id == trip_id))
    if per_trip + adding > MAX_PHOTOS_PER_TRIP:
        return f"this trip's scrapbook is full ({MAX_PHOTOS_PER_TRIP} photos)"
    if await session.scalar(select(func.count()).select_from(Photo)) + adding > MAX_PHOTOS_TOTAL:
        return "photo storage on this server is full"
    return None


async def save_variants(session: Any, trip: Trip, run_id: str, its: list[Itinerary]) -> list[ItineraryRow]:
    rows = []
    for it in its:
        data = it.model_dump(mode="json")
        row = ItineraryRow(trip_id=trip.id, run_id=run_id, label=it.brief.label, version=1, data=data)
        session.add(row)
        await session.flush()
        session.add(ItineraryVersion(itinerary_id=row.id, version=1, data=data, op={"type": "variant"}, author="agent"))
        rows.append(row)
    trip.voting_run_id = run_id
    return rows


def outcome_text(it: Itinerary) -> str:
    b = it.brief
    errors = [i.message for i in it.validation.issues if i.severity == "error"]
    head = (
        f"Here's your {len(it.days)}-day plan for {', '.join(d.split(',')[0] for d in b.destinations)}: "
        f"about {it.total_pp:.0f} {b.currency} per person."
    )
    if not errors:
        return head + " Every stop is open when you get there and fits the budget."
    return head + " A few things still need a look: " + "; ".join(errors[:3])


def variant_line(i: int, it: Itinerary) -> str:
    stops = [s.place.name for d in it.days for s in d.slots if s.place and s.kind == "activity"][:3]
    return f"{i + 1}. {it.brief.label}: {it.total_pp:.0f} {it.brief.currency} pp · {', '.join(stops)}"


class Outbox:
    """Mirrors the agent's output into the chat app the trip lives in. Delivery failures never fail the run."""

    def __init__(self, ctx: dict, trip: Trip) -> None:
        self.adapter = ctx.get("channels", {}).get(trip.channel) if trip.channel != "web" else None
        self.chat = trip.chat_id or ""
        self.status_id: str | None = None
        self.last_step = ""

    async def say(self, text: str, quick: list[str] | None = None) -> None:
        if self.adapter:
            try:
                await self.adapter.send(self.chat, Outbound(text, quick or []))
            except Exception:
                log.exception("channel send failed")

    async def progress(self, step: str) -> None:
        if not self.adapter or step == self.last_step or self.adapter.name == "imessage":  # no edits on iMessage
            return
        self.last_step = step
        try:
            if self.status_id:
                await self.adapter.edit(self.chat, self.status_id, f"⏳ {step}…")
            else:
                self.status_id = await self.adapter.send(self.chat, Outbound(f"⏳ {step}…"))
        except Exception:
            log.exception("channel progress failed")

    async def poll(self, question: str, options: list[str]) -> str | None:
        if not self.adapter:
            return None
        try:
            return await self.adapter.poll(self.chat, question, options)
        except Exception:
            log.exception("channel poll failed")
            return None


async def emit(ctx: dict, trip_id: str, run_id: str | None, event: dict[str, Any]) -> None:
    """One event to every listener: the run's SSE log and the trip's live channel (rooms, other tabs)."""
    if run_id:
        await ctx["events"].add(run_id, event)
    await ctx["live"].publish(trip_id, event | ({"run_id": run_id} if run_id else {}))


async def add_message(ctx: dict, trip_id: str, run_id: str | None, text: str, **blocks: Any) -> None:
    async with ctx["sessions"]() as s:
        msg = Message(trip_id=trip_id, role="assistant", author="Wayfare", text=text, blocks=blocks)
        s.add(msg)
        await s.commit()
        await emit(
            ctx,
            trip_id,
            run_id,
            {"type": "message", "id": msg.id, "role": "assistant", "author": "Wayfare", "text": text, **blocks},
        )


def tracing(trip_id: str, run_id: str) -> dict:
    """Langfuse traces of every agent run, when LANGFUSE_PUBLIC_KEY/SECRET_KEY are set (Hobby tier is free)."""
    if not os.environ.get("LANGFUSE_SECRET_KEY"):
        return {}
    from langfuse.langchain import CallbackHandler

    return {
        "callbacks": [CallbackHandler()],
        "run_name": "wayfare-plan",
        "metadata": {"langfuse_session_id": trip_id, "langfuse_tags": ["wayfare"], "run_id": run_id},
    }


async def traced(trip_id: str, run_id: str, name: str, work: Any) -> Any:
    """Run an awaitable as one traced step, so its LLM calls nest under it in Langfuse (LangChain hands the config to
    child calls through context variables). Without Langfuse keys it is just `await work`."""
    config = tracing(trip_id, run_id)
    if not config:
        return await work
    from langchain_core.runnables import RunnableLambda

    async def step(_: Any) -> Any:
        return await work

    return await RunnableLambda(step).ainvoke(None, config={**config, "run_name": f"wayfare-{name}"})


async def _graph_run(ctx: dict, run_id: str, trip_id: str, outbox: Outbox, graph: Any, state: dict) -> dict:
    final: dict[str, Any] = {}
    config = {"configurable": {"tools": ctx["tools"], "llm": ctx["llm"]}, **tracing(trip_id, run_id)}
    async for mode, chunk in graph.astream(state, config=config, stream_mode=["custom", "values"]):
        if mode == "custom":
            await emit(ctx, trip_id, run_id, {"type": "progress", "step": chunk["progress"]})
            await outbox.progress(chunk["progress"])
        else:
            final = chunk
    return final


async def chat_turn(ctx: dict, trip_id: str, run_id: str) -> None:
    sessions, llm = ctx["sessions"], ctx["llm"]
    started = time.monotonic()
    before = dict(getattr(llm, "tokens", {"input": 0, "output": 0}))
    outbox: Outbox | None = None
    try:
        async with sessions() as s:
            trip = await s.get(Trip, trip_id)
            outbox = Outbox(ctx, trip)
            if llm is None:
                raise RuntimeError("no LLM configured: set GROQ_API_KEY for the worker")
            if await ctx["limits"].hit("llm-runs", 3600) > LLM_RUNS_PER_HOUR:
                raise OverCapacity("hourly LLM run cap reached")
            if await ctx["limits"].hit(f"llm-runs:{trip_id}", 3600) > LLM_RUNS_PER_TRIP_HOUR:
                raise OverCapacity("this trip's hourly LLM run cap reached")  # one busy group can't take them all
            (await s.get(Run, run_id)).status = "running"
            msgs = (await s.execute(select(Message).where(Message.trip_id == trip_id).order_by(Message.id))).scalars()
            msgs = list(msgs)
            seen_id = max((m.id for m in msgs), default=0)
            history = [("assistant" if m.role == "assistant" else (m.author or "user"), m.text) for m in msgs]
            members = (await s.execute(select(Member).where(Member.trip_id == trip_id))).scalars()
            names = [m.display_name for m in members]
            row = await active_itinerary(s, trip)
            current = Itinerary.model_validate(row.data) if row else None
            base_version = row.version if row else 0
            await s.commit()
        group = len(names) > 1
        await emit(ctx, trip_id, run_id, {"type": "progress", "step": "Thinking"})
        decision = await traced(
            trip_id, run_id, "concierge", concierge_turn(llm, history, current, members=names if group else None)
        )
        async with sessions() as s:
            (await s.get(Run, run_id)).action = decision.action
            await s.commit()
        await add_message(ctx, trip_id, run_id, decision.reply, quick_replies=decision.quick_replies)
        await outbox.say(decision.reply, decision.quick_replies)

        if decision.action == "plan" and group:
            await _plan_group(ctx, trip_id, run_id, outbox, history)
        elif decision.action in ("plan", "refine"):
            await _plan_or_refine(
                ctx, trip_id, run_id, outbox, decision.action, decision.request, current, base_version
            )
        await _finish(ctx, run_id, "done", None, started, before)
        await emit(ctx, trip_id, run_id, {"type": "done"})
        await _follow_up(ctx, trip_id, seen_id)
    except Exception as e:
        log.exception("chat turn failed")
        if llm is None:
            text = "Wayfare's AI isn't configured on this server yet (GROQ_API_KEY is missing)."
        elif isinstance(e, RateLimitError | OverCapacity):
            text = "I've hit the AI's free-tier limit for now. Please try again in a few minutes."
        elif isinstance(e, GroupConflict):
            text = f"I can't plan this yet: {e}. Can you sort that out between you?"
        else:
            text = "Sorry, something went wrong while planning. Please try again in a moment."
        await add_message(ctx, trip_id, run_id, text, error=True)
        if outbox:
            await outbox.say(text)
        await _finish(ctx, run_id, "failed", f"{type(e).__name__}: {e}", started, before)
        await emit(ctx, trip_id, run_id, {"type": "error", "text": text})


async def _follow_up(ctx: dict, trip_id: str, seen_id: int) -> None:
    """Someone asked Wayfare something while this run was busy: answer it now instead of dropping it."""
    async with ctx["sessions"]() as s:
        newer = (
            (
                await s.execute(
                    select(Message).where(Message.trip_id == trip_id, Message.id > seen_id, Message.role == "user")
                )
            )
            .scalars()
            .all()
        )
        if not any(m.blocks.get("addressed") for m in newer):
            return
        run = Run(trip_id=trip_id)
        s.add(run)
        await s.commit()
    await ctx["queue"].enqueue("chat_turn", trip_id=trip_id, run_id=run.id)


async def _plan_group(ctx: dict, trip_id: str, run_id: str, outbox: Outbox, history: list[tuple[str, str]]) -> None:
    transcript = "\n".join(f"{who}: {text}" for who, text in history if who != "assistant")
    final = await _graph_run(ctx, run_id, trip_id, outbox, build_group_graph(), {"transcript": transcript})
    its = variant_order(final["briefs"], final["itineraries"])
    if len(its) == 1:  # nothing to vote on (and chat-app polls need 2+ options)
        async with ctx["sessions"]() as s:
            trip = await s.get(Trip, trip_id)
            row = await save_version(s, trip, its[0], {"type": "plan", "group": True}, "agent")
            trip.title, trip.voting_run_id = " → ".join(d.split(",")[0] for d in its[0].brief.destinations), None
            await s.commit()
        text = outcome_text(its[0])
        await emit(ctx, trip_id, run_id, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
        await add_message(ctx, trip_id, run_id, text, itinerary_id=row.id, version=row.version)
        await outbox.say(text + f"\nOpen it: {share_url(ctx['settings'], trip_id)}")
        return
    async with ctx["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        rows = await save_variants(s, trip, run_id, its)
        trip.title = " → ".join(d.split(",")[0] for d in its[0].brief.destinations)
        await s.commit()
    text = f"Here are {len(its)} options. Vote for your favourite:\n" + "\n".join(
        variant_line(i, it) for i, it in enumerate(its)
    )
    ids = [r.id for r in rows]
    await add_message(ctx, trip_id, run_id, text, variants=ids)
    await emit(ctx, trip_id, run_id, {"type": "variants", "variants": ids})
    await outbox.say(text + f"\nDetails: {share_url(ctx['settings'], trip_id)}")
    poll_ref = await outbox.poll(
        "Which plan should we go with?", [f"{i + 1}. {it.brief.label}" for i, it in enumerate(its)]
    )
    if poll_ref and outbox.adapter:
        async with ctx["sessions"]() as s:
            await s.merge(
                Poll(channel=outbox.adapter.name, poll_ref=poll_ref, trip_id=trip_id, run_id=run_id, options=ids)
            )
            await s.commit()


async def _plan_or_refine(
    ctx: dict,
    trip_id: str,
    run_id: str,
    outbox: Outbox,
    action: str,
    request: str,
    current: Itinerary | None,
    base_version: int,
) -> None:
    for attempt in range(2):  # a canvas edit during the run → redo the refinement on the newer version
        if action == "plan":
            final = await _graph_run(ctx, run_id, trip_id, outbox, build_graph(), {"request": request})
            op = {"type": "plan", "request": request}
        else:
            assert current
            state = state_from(current) | {"instruction": request}
            final = await _graph_run(ctx, run_id, trip_id, outbox, build_refine_graph(), state)
            op = {"type": "refine", "instruction": request}
        it: Itinerary = final["itinerary"]
        async with ctx["sessions"]() as s:
            trip = await s.get(Trip, trip_id)
            latest = await active_itinerary(s, trip, lock=True)
            moved = (latest.version if latest else 0) != base_version
            if moved and action == "refine" and attempt == 0 and latest:
                current, base_version = Itinerary.model_validate(latest.data), latest.version
                await s.rollback()
                await emit(ctx, trip_id, run_id, {"type": "progress", "step": "Including your latest edits"})
                continue
            row = await save_version(s, trip, it, op, "agent")
            trip.title = " → ".join(d.split(",")[0] for d in it.brief.destinations)
            trip.voting_run_id = None
            await s.commit()
        text = outcome_text(it)
        if moved and action == "plan":
            text += " (This new plan replaced the canvas edits you made meanwhile; Undo brings them back.)"
        await emit(ctx, trip_id, run_id, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
        await add_message(ctx, trip_id, run_id, text, itinerary_id=row.id, version=row.version)
        await outbox.say(text + f"\nOpen it: {share_url(ctx['settings'], trip_id)}")
        return


async def _finish(ctx: dict, run_id: str, status: str, error: str | None, started: float, before: dict) -> None:
    tokens = getattr(ctx["llm"], "tokens", {"input": 0, "output": 0})
    async with ctx["sessions"]() as s:
        run = await s.get(Run, run_id)
        run.status, run.error = status, error
        run.latency_ms = round((time.monotonic() - started) * 1000)
        # shortcut: a shared LLM client's counter; per-run deltas drift if one worker runs jobs concurrently
        run.tokens_in = tokens["input"] - before.get("input", 0)
        run.tokens_out = tokens["output"] - before.get("output", 0)
        await s.commit()


async def render_pdf(ctx: dict, trip_id: str, version: int) -> bytes:
    """Print the web app's print view with headless Chromium, so the PDF matches what people see."""
    settings = ctx["settings"]
    url = f"{settings.web_url}/print/{trip_id}?sig={share_sig(settings.share_secret, trip_id)}&v={version}"
    if os.environ.get("PDF_MAPS", "1") == "0":  # day maps cost ~280 MB of WebGL in Chromium; off on 512 MB hosts
        url += "&maps=0"
    async with HEAVY:
        return await ctx["render_pdf"](url)


async def stored_pdf(ctx: dict, prefix: str, name: str, render: Any) -> str:
    """Render once into object storage under `prefix/name.pdf` and drop older copies under the prefix. Returns the
    key, so only a short string crosses the job queue (Redis is 25 MB on the free tier, a PDF can be a few MB)."""
    storage, key = ctx["storage"], f"{prefix}/{name}.pdf"
    if await storage.exists(key):
        return key
    await storage.put(key, await render(), "application/pdf")
    for old in await storage.list(prefix + "/"):
        if old != key:
            await storage.delete(old)
    return key


def itinerary_pdf_key(itinerary_id: str, version: int) -> tuple[str, str]:
    return f"exports/itinerary/{itinerary_id}", f"v{version}"


async def itinerary_pdf(ctx: dict, trip_id: str, itinerary_id: str, version: int) -> str:
    prefix, name = itinerary_pdf_key(itinerary_id, version)
    return await stored_pdf(ctx, prefix, name, lambda: render_pdf(ctx, trip_id, version))


async def scrapbook_pdf(ctx: dict, trip_id: str, fingerprint: str) -> str:
    """Keyed by a fingerprint of the photos (ids, captions, places): a new photo or caption makes a new PDF."""
    return await stored_pdf(
        ctx, f"exports/scrapbook/{trip_id}", fingerprint, lambda: render_scrapbook_pdf(ctx, trip_id)
    )


async def export_to_chat(ctx: dict, trip_id: str) -> None:
    """`/export` in a chat app: render the active itinerary and post the PDF into the conversation."""
    async with ctx["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        row = await active_itinerary(s, trip)
    outbox = Outbox(ctx, trip)
    if not outbox.adapter:
        return
    if row is None:
        await outbox.say("There's no chosen plan to export yet.")
        return
    try:
        pdf = await render_pdf(ctx, trip_id, row.version)
        await outbox.adapter.send_document(outbox.chat, f"wayfare-{trip_id[:8]}.pdf", pdf, f"{trip.title} itinerary")
    except Exception:
        log.exception("export to chat failed")
        await outbox.say("Sorry, I couldn't make the PDF right now.")


async def playwright_pdf(url: str) -> bytes:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--use-gl=swiftshader", "--enable-webgl"])
        try:
            page = await browser.new_page(viewport={"width": 1100, "height": 1400})
            await page.goto(url, wait_until="networkidle", timeout=45_000)
            await page.wait_for_function("window.__wayfareReady === true", timeout=30_000)
            return await page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"},
            )
        finally:
            await browser.close()


# ---------------------------------------------------------------- scrapbook


async def process_photo(ctx: dict, photo_id: str) -> None:
    """Uploaded original → EXIF-free display + thumbnail copies, matched to the stop it was taken at."""

    sessions, storage = ctx["sessions"], ctx["storage"]
    async with sessions() as s:
        photo = await s.get(Photo, photo_id)
        if photo is None:
            return
        trip = await s.get(Trip, photo.trip_id)
        row = await active_itinerary(s, trip)
    it = Itinerary.model_validate(row.data) if row else None
    try:
        data = await storage.get(photo.original_key)
        async with HEAVY:  # off the event loop: the API may share this process (RUN_WORKER)
            info = await asyncio.to_thread(process, data)
        del data
        base = photo.original_key.rsplit("/", 1)[0]
        await storage.put(f"{base}/display.webp", info.display, "image/webp")
        await storage.put(f"{base}/thumb.webp", info.thumb, "image/webp")
        spot = place_photo(info.lat, info.lng, info.taken_at, it)
    except Exception as e:  # a photo must never stay "processing": report it as failed
        if not isinstance(e, BadImage):
            log.exception("photo %s failed", photo_id)
        async with sessions() as s:
            p = await s.get(Photo, photo_id)
            p.status, p.error = "failed", str(e) if isinstance(e, BadImage) else "couldn't process this photo"
            await s.commit()
        await storage.delete(photo.original_key)
        await emit(ctx, photo.trip_id, None, {"type": "photos"})
        return
    await storage.delete(photo.original_key)  # served copies exist; the original (exact GPS, device) isn't kept
    async with sessions() as s:
        p = await s.get(Photo, photo_id)
        p.status, p.display_key, p.thumb_key, p.taken_at = (
            "ready",
            f"{base}/display.webp",
            f"{base}/thumb.webp",
            info.taken_at,
        )
        p.lat, p.lng, p.place_id, p.place_name, p.slot_id, p.placed_by = (
            spot.lat,
            spot.lng,
            spot.place_id,
            spot.place_name,
            spot.slot_id,
            spot.placed_by,
        )
        await s.commit()
    if spot.lat is not None and spot.lng is not None:  # matched stop, or a landmark off the plan (keyed by location)
        await ensure_landmark(ctx, spot.place_id or group_key(spot.lat, spot.lng), spot.lat, spot.lng)
    await emit(ctx, photo.trip_id, None, {"type": "photos"})


def group_key(lat: float, lng: float) -> str:
    """Photos without a matched stop are grouped (and get landmark models) by ~100 m cell."""
    return f"{lat:.3f},{lng:.3f}"


async def ensure_landmark(ctx: dict, place_id: str, lat: float, lng: float) -> None:
    """Look up (once per place) a 3D model for this landmark and keep a copy, so the map never hits 3dmr.eu."""

    async with ctx["sessions"]() as s:
        if await s.get(LandmarkModel, place_id):
            return
    try:
        found = await find_landmark_model(ctx["web"], lat, lng)
    except Exception:
        log.exception("3dmr lookup failed")  # try again next time a photo lands here
        return
    model = LandmarkModel(place_id=place_id, source="none")
    if found:
        info, glb = found
        key = f"landmarks/3dmr-{info['id']}.glb"
        await ctx["storage"].put(key, glb, "model/gltf-binary")
        model = LandmarkModel(
            place_id=place_id,
            source="3dmr",
            model_id=str(info["id"]),
            storage_key=key,
            title=info.get("title"),
            lat=info.get("lat"),
            lng=info.get("lon"),
            attribution=model_credit(info),
        )
    async with ctx["sessions"]() as s:
        await s.merge(model)
        await s.commit()


async def import_chat_photo(ctx: dict, trip_id: str, member_id: str, author: str, channel: str, ref: str) -> None:
    """A photo sent to the bot in a chat app goes into the trip's scrapbook."""

    adapter = ctx.get("channels", {}).get(channel)
    if adapter is None:
        return
    try:
        data = await adapter.fetch_photo(ref)
    except Exception:
        log.exception("couldn't download %s photo", channel)
        return
    if len(data) > MAX_BYTES:
        return
    async with ctx["sessions"]() as s:
        if await photo_quota_error(s, trip_id, 1):
            return
    photo_id = new_id()
    photo = Photo(
        id=photo_id,
        trip_id=trip_id,
        member_id=member_id,
        author=author,
        original_key=f"trips/{trip_id}/photos/{photo_id}/original",
    )
    await ctx["storage"].put(photo.original_key, data, "application/octet-stream")
    async with ctx["sessions"]() as s:
        s.add(photo)
        await s.commit()
    await process_photo(ctx, photo.id)


async def landmark_for(ctx: dict, place_id: str, lat: float, lng: float) -> None:
    await ensure_landmark(ctx, place_id, lat, lng)


async def render_scrapbook_pdf(ctx: dict, trip_id: str) -> bytes:
    settings = ctx["settings"]
    url = f"{settings.web_url}/print/{trip_id}/scrapbook?psig={scrapbook_sig(settings.share_secret, trip_id)}"
    async with HEAVY:
        return await ctx["render_pdf"](url)

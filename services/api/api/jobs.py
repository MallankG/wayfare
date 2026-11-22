"""Worker jobs. `ctx` (arq's job context) carries: sessions, events, tools, llm, settings, render_pdf."""

import hashlib
import hmac
import logging
import time
from typing import Any

from agents.concierge import concierge_turn
from agents.graph import build_graph, build_refine_graph
from agents.nodes import state_from
from agents.schemas import Itinerary
from sqlalchemy import select

from api.db import ItineraryRow, ItineraryVersion, Message, Run, Trip

log = logging.getLogger(__name__)


def share_sig(secret: str, trip_id: str) -> str:
    return hmac.new(secret.encode(), trip_id.encode(), hashlib.sha256).hexdigest()[:32]


async def current_itinerary(session, trip_id: str, lock: bool = False) -> ItineraryRow | None:
    q = select(ItineraryRow).where(ItineraryRow.trip_id == trip_id)
    return (await session.execute(q.with_for_update() if lock else q)).scalar_one_or_none()


async def save_version(session, trip_id: str, it: Itinerary, op: dict, author: str) -> ItineraryRow:
    """New itinerary, or a new version of the trip's existing one (agent replans and refinements are versions too)."""
    data = it.model_dump(mode="json")
    row = await current_itinerary(session, trip_id, lock=True)  # serialises version numbers across writers
    if row is None:
        row = ItineraryRow(trip_id=trip_id, version=1, data=data)
        session.add(row)
        await session.flush()
    else:
        row.version += 1
        row.data = data
    session.add(ItineraryVersion(itinerary_id=row.id, version=row.version, data=data, op=op, author=author))
    return row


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


async def _graph_run(ctx: dict, run_id: str, graph, state: dict) -> Itinerary:
    final: dict[str, Any] = {}
    async for mode, chunk in graph.astream(
        state, config={"configurable": {"tools": ctx["tools"], "llm": ctx["llm"]}}, stream_mode=["custom", "values"]
    ):
        if mode == "custom":
            await ctx["events"].add(run_id, {"type": "progress", "step": chunk["progress"]})
        else:
            final = chunk
    return final["itinerary"]


async def chat_turn(ctx: dict, trip_id: str, run_id: str) -> None:
    events, sessions, llm = ctx["events"], ctx["sessions"], ctx["llm"]
    started = time.monotonic()
    before = dict(getattr(llm, "tokens", {"input": 0, "output": 0}))
    try:
        if llm is None:
            raise RuntimeError("no LLM configured: set GROQ_API_KEY for the worker")
        async with sessions() as s:
            run = await s.get(Run, run_id)
            run.status = "running"
            msgs = (await s.execute(select(Message).where(Message.trip_id == trip_id).order_by(Message.id))).scalars()
            history = [(m.role, m.text) for m in msgs]
            row = await current_itinerary(s, trip_id)
            current = Itinerary.model_validate(row.data) if row else None
            base_version = row.version if row else 0
            await s.commit()
        await events.add(run_id, {"type": "progress", "step": "Thinking"})
        decision = await concierge_turn(llm, history, current)
        async with sessions() as s:
            s.add(
                Message(
                    trip_id=trip_id,
                    role="assistant",
                    text=decision.reply,
                    blocks={"quick_replies": decision.quick_replies},
                )
            )
            (await s.get(Run, run_id)).action = decision.action
            await s.commit()
        await events.add(
            run_id,
            {"type": "message", "role": "assistant", "text": decision.reply, "quick_replies": decision.quick_replies},
        )

        if decision.action in ("plan", "refine"):
            for _attempt in range(2):  # a canvas edit during the run → redo the refinement on the newer version
                if decision.action == "plan":
                    it = await _graph_run(ctx, run_id, build_graph(), {"request": decision.request})
                    op = {"type": "plan", "request": decision.request}
                else:
                    assert current
                    state = state_from(current) | {"instruction": decision.request}
                    it = await _graph_run(ctx, run_id, build_refine_graph(), state)
                    op = {"type": "refine", "instruction": decision.request}
                async with sessions() as s:
                    latest = await current_itinerary(s, trip_id, lock=True)
                    moved = (latest.version if latest else 0) != base_version
                    if moved and decision.action == "refine" and _attempt == 0 and latest:
                        current, base_version = Itinerary.model_validate(latest.data), latest.version
                        await events.add(run_id, {"type": "progress", "step": "Including your latest edits"})
                        continue
                    row = await save_version(s, trip_id, it, op, "agent")
                    trip = await s.get(Trip, trip_id)
                    trip.title = " → ".join(d.split(",")[0] for d in it.brief.destinations)
                    text = outcome_text(it)
                    if moved and decision.action == "plan":
                        text += " (This new plan replaced the canvas edits you made meanwhile; Undo brings them back.)"
                    s.add(
                        Message(
                            trip_id=trip_id,
                            role="assistant",
                            text=text,
                            blocks={"itinerary_id": row.id, "version": row.version},
                        )
                    )
                    await s.commit()
                await events.add(run_id, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
                await events.add(run_id, {"type": "message", "role": "assistant", "text": text})
                break
        await _finish(ctx, run_id, "done", None, started, before)
        await events.add(run_id, {"type": "done"})
    except Exception as e:
        log.exception("chat turn failed")
        text = (
            "Wayfare's AI isn't configured on this server yet (GROQ_API_KEY is missing)."
            if llm is None
            else "Sorry, something went wrong while planning. Please try again in a moment."
        )
        async with sessions() as s:
            s.add(Message(trip_id=trip_id, role="assistant", text=text, blocks={"error": True}))
            await s.commit()
        await _finish(ctx, run_id, "failed", f"{type(e).__name__}: {e}", started, before)
        await events.add(run_id, {"type": "error", "text": text})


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
    return await ctx["render_pdf"](url)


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

"""Trip domain logic shared by the HTTP API and the chat-app webhooks: members, voting, and incoming chat events."""

import hashlib
import logging
from datetime import UTC, timedelta
from typing import Any

from agents.concierge import summarise
from agents.schemas import Itinerary
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from api.channels import HELP, ChatEvent, VoteEvent
from api.db import ItineraryRow, Member, Message, Poll, ProcessedEvent, Run, Trip, Vote, new_id, now
from api.jobs import Outbox, active_itinerary, add_message, emit, share_url

log = logging.getLogger(__name__)
RUN_STALE_AFTER = timedelta(minutes=15)  # > worker job_timeout: a run this old died with its worker
MAX_MEMBERS = 12
BOT_NAME = "wayfare"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def member_by_token(s: Any, trip_id: str, token: str | None) -> Member | None:
    if not token:
        return None
    q = select(Member).where(Member.trip_id == trip_id, Member.token_hash == hash_token(token))
    return (await s.execute(q)).scalar_one_or_none()


async def members_of(s: Any, trip_id: str) -> list[Member]:
    return list(
        (await s.execute(select(Member).where(Member.trip_id == trip_id).order_by(Member.created_at))).scalars()
    )


async def active_run(s: Any, trip_id: str) -> Run | None:
    """The trip's in-flight run. Runs older than RUN_STALE_AFTER died with a worker: mark them failed, don't block."""
    q = select(Run).where(Run.trip_id == trip_id, Run.status.in_(("queued", "running"))).order_by(Run.created_at.desc())
    cutoff = now() - RUN_STALE_AFTER
    live = None
    for r in (await s.execute(q)).scalars().all():
        created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=UTC)  # SQLite drops tz
        if created < cutoff:
            r.status, r.error = "failed", "expired: no result before the job timeout"
        elif live is None:
            live = r
    return live


def addressed_in_room(text: str, member_count: int) -> bool:
    """In a group, Wayfare answers only when someone talks to it; alone, every message is for it."""
    t = text.strip().lower()
    return member_count <= 1 or f"@{BOT_NAME}" in t or t.startswith("/")


async def variants_payload(s: Any, trip: Trip) -> list[dict]:
    if not trip.voting_run_id:
        return []
    rows = (
        (
            await s.execute(
                select(ItineraryRow).where(ItineraryRow.run_id == trip.voting_run_id).order_by(ItineraryRow.updated_at)
            )
        )
        .scalars()
        .all()
    )
    votes = (
        await s.execute(
            select(Vote, Member.display_name)
            .join(Member, Member.id == Vote.member_id)
            .where(Vote.run_id == trip.voting_run_id)
        )
    ).all()
    out = []
    for r in rows:
        it = Itinerary.model_validate(r.data)
        out.append(
            {
                "id": r.id,
                "label": r.label,
                "total_pp": it.total_pp,
                "currency": it.brief.currency,
                "budget_pp": it.brief.budget_pp,
                "days": len(it.days),
                "pace": it.brief.pace,
                "comfort": it.brief.comfort,
                "highlights": [sl.place.name for d in it.days for sl in d.slots if sl.place and sl.kind == "activity"][
                    :5
                ],
                "cost_breakdown": it.cost_breakdown,
                "errors": sum(i.severity == "error" for i in it.validation.issues),
                "votes": [name for v, name in votes if v.itinerary_id == r.id],
            }
        )
    return out


async def choose_variant(d: dict, trip_id: str, itinerary_id: str, chooser: str) -> None:
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id, with_for_update=True)
        row = await s.get(ItineraryRow, itinerary_id)
        if trip is None or row is None or row.trip_id != trip_id or row.run_id != trip.voting_run_id:
            return
        trip.active_itinerary_id, trip.voting_run_id = row.id, None
        await s.commit()
    text = f"We're going with {row.label} 🎉 ({chooser}). You can keep editing it on the canvas."
    await add_message(d, trip_id, None, text, itinerary_id=row.id, version=row.version)
    await emit(d, trip_id, None, {"type": "itinerary", "itinerary_id": row.id, "version": row.version})
    await Outbox(d, trip).say(text + f"\n{share_url(d['settings'], trip_id)}")


async def cast_vote(d: dict, trip_id: str, member_id: str, itinerary_id: str) -> list[dict]:
    """Record a vote. A variant with votes from more than half of the members wins automatically."""
    async with d["sessions"]() as s:
        trip = await s.get(Trip, trip_id)
        row = await s.get(ItineraryRow, itinerary_id)
        if trip is None or not trip.voting_run_id or row is None or row.run_id != trip.voting_run_id:
            raise ValueError("there's no open vote for that plan")
        await s.merge(Vote(run_id=trip.voting_run_id, member_id=member_id, itinerary_id=itinerary_id))
        await s.commit()
        members = await s.scalar(select(func.count()).select_from(Member).where(Member.trip_id == trip_id))
        votes = await s.scalar(
            select(func.count())
            .select_from(Vote)
            .where(Vote.run_id == trip.voting_run_id, Vote.itinerary_id == itinerary_id)
        )
        payload = await variants_payload(s, trip)
    await emit(d, trip_id, None, {"type": "votes", "variants": payload})
    if votes * 2 > (members or 1):
        await choose_variant(d, trip_id, itinerary_id, "most of you voted for it")
    return payload


# ---------------------------------------------------------------- chat apps


async def _member_for(s: Any, trip: Trip, channel: str, user_id: str, name: str) -> Member:
    q = select(Member).where(Member.trip_id == trip.id, Member.channel == channel, Member.external_id == user_id)
    m = (await s.execute(q)).scalar_one_or_none()
    if m is None:
        m = Member(id=new_id(), trip_id=trip.id, display_name=name, channel=channel, external_id=user_id)
        s.add(m)
        await s.flush()
    elif m.display_name != name:
        m.display_name = name
    return m


async def ingest(d: dict, ev: ChatEvent | VoteEvent) -> None:
    """One webhook event from Telegram / Discord / iMessage. Idempotent on the platform's event id; if handling
    fails, the id is released so the platform's retry gets another go."""
    if isinstance(ev, ChatEvent) and not ev.text.strip() and not ev.command and not ev.photos:
        return  # e.g. Discord messages without the content intent: nothing to read
    async with d["sessions"]() as s:
        s.add(ProcessedEvent(channel=ev.channel, event_id=ev.event_id))
        try:
            await s.commit()
        except IntegrityError:
            return  # a platform retry of something we already handled
    try:
        await _handle(d, ev)
    except Exception:
        async with d["sessions"]() as s:
            await s.delete(await s.get(ProcessedEvent, (ev.channel, ev.event_id)))
            await s.commit()
        raise


async def _handle(d: dict, ev: ChatEvent | VoteEvent) -> None:

    if isinstance(ev, VoteEvent):
        async with d["sessions"]() as s:
            poll = await s.get(Poll, (ev.channel, ev.poll_ref))
            trip = await s.get(Trip, poll.trip_id) if poll else None
            if poll is None or trip is None or not 0 <= ev.option < len(poll.options):
                return
            m = await _member_for(s, trip, ev.channel, ev.user_id, ev.user_name)
            await s.commit()
        await _vote_quietly(d, trip.id, m.id, poll.options[ev.option])
        return

    async with d["sessions"]() as s:
        q = select(Trip).where(Trip.channel == ev.channel, Trip.chat_id == ev.chat_id)
        trip = (await s.execute(q)).scalar_one_or_none()
        if trip and ev.command == "newtrip":
            trip.chat_id = f"{ev.chat_id}#archived-{trip.id}"  # keep the old trip, free the chat for a new one
            await s.flush()
            trip = None
        if trip is None:
            if not ev.addressed:
                return  # group chatter before anyone talks to Wayfare
            trip = Trip(id=new_id(), channel=ev.channel, chat_id=ev.chat_id)
            s.add(trip)
            await s.flush()
        member = await _member_for(s, trip, ev.channel, ev.user_id, ev.user_name)
        await s.commit()
        trip_id, member_id = trip.id, member.id
    outbox = Outbox(d, trip)

    if ev.photos:  # into the trip's scrapbook (worker downloads, strips EXIF, places them)
        for ref in ev.photos[:20]:
            await d["queue"].enqueue(
                "import_chat_photo",
                trip_id=trip_id,
                member_id=member_id,
                author=ev.user_name,
                channel=ev.channel,
                ref=ref,
            )
        n = len(ev.photos[:20])
        await outbox.say(f"📸 Added {n} photo{'s' if n > 1 else ''} to the trip scrapbook.")
        if not ev.text.strip() and not ev.command:
            return
    if ev.command == "help":
        await outbox.say(HELP)
        return
    if ev.command == "status":
        async with d["sessions"]() as s:
            row = await active_itinerary(s, trip)
        text = summarise(Itinerary.model_validate(row.data)) if row else "No plan yet. Tell me where you'd like to go!"
        await outbox.say(text + (f"\n{share_url(d['settings'], trip_id)}" if row else ""))
        return
    if ev.command == "export":
        await d["queue"].enqueue("export_to_chat", trip_id=trip_id)
        return
    if ev.command == "vote":  # iMessage: a numbered reply while a text poll is open
        async with d["sessions"]() as s:
            poll = await s.get(Poll, (ev.channel, f"text:{ev.chat_id}"))
        if poll and ev.text.isdigit() and poll.run_id == trip.voting_run_id and 1 <= int(ev.text) <= len(poll.options):
            await _vote_quietly(d, trip_id, member_id, poll.options[int(ev.text) - 1])
        return
    if ev.command == "newtrip" and not ev.text:
        await outbox.say("New trip started 🧳 Where to? Everyone can share budget, dates and what they love.")
        return

    text = ("Let's plan the trip now. " + ev.text).strip() if ev.command == "plan" else ev.text
    async with d["sessions"]() as s:
        msg = Message(
            trip_id=trip_id,
            member_id=member_id,
            author=ev.user_name,
            role="user",
            text=text[:4000],
            blocks={"addressed": ev.addressed},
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
                "author": ev.user_name,
                "member_id": member_id,
                "text": msg.text,
            },
        )
    if ev.addressed:
        await start_run(d, trip_id, busy_reply=outbox)


async def _vote_quietly(d: dict, trip_id: str, member_id: str, itinerary_id: str) -> None:
    try:
        await cast_vote(d, trip_id, member_id, itinerary_id)
    except ValueError:
        log.info("vote ignored: no open vote for trip %s", trip_id)


async def start_run(d: dict, trip_id: str, busy_reply: Outbox | None = None) -> str | None:
    """Queue a chat turn unless one is already running for this trip (one at a time, enforced under a row lock)."""
    async with d["sessions"]() as s:
        await s.execute(select(Trip.id).where(Trip.id == trip_id).with_for_update())
        if await active_run(s, trip_id):
            await s.commit()
            if busy_reply:
                await busy_reply.say("Still working on the last request, one moment…")
            return None
        run = Run(trip_id=trip_id)
        s.add(run)
        await s.commit()
    await d["queue"].enqueue("chat_turn", trip_id=trip_id, run_id=run.id)
    return run.id

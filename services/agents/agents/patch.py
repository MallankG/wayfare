"""Canvas edits (PRD §5.4). Every edit is a patch op. The engine re-times the affected days and re-validates.

No LLM on this path: an edit comes back in about the time the routing calls take (cached legs are instant).
"""

import asyncio
import re
from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from agents.nodes import assemble, leg_context, minutes_between, stay_for
from agents.scheduler import schedule_day
from agents.schemas import City, DayDraft, Itinerary, PlaceRef, PlannedStop, Slot
from agents.tools.geo import haversine_m


class MoveSlot(BaseModel):
    type: Literal["move_slot"] = "move_slot"
    slot_id: str
    to_day: int
    to_index: int


class UpdateSlot(BaseModel):
    type: Literal["update_slot"] = "update_slot"
    slot_id: str
    duration_min: int | None = Field(None, ge=15, le=12 * 60)
    pinned_start: time | None = None
    clear_pin: bool = False
    notes: str | None = Field(None, max_length=2000)


class RemoveSlot(BaseModel):
    type: Literal["remove_slot"] = "remove_slot"
    slot_id: str


class AddSlot(BaseModel):
    type: Literal["add_slot"] = "add_slot"
    day: int
    index: int
    place: PlaceRef
    kind: Literal["activity", "meal"] = "activity"
    duration_min: int = Field(60, ge=15, le=12 * 60)
    cost: float = Field(0, ge=0)


class LockSlot(BaseModel):
    type: Literal["lock_slot"] = "lock_slot"
    slot_id: str
    locked: bool


PatchOp = Annotated[MoveSlot | UpdateSlot | RemoveSlot | AddSlot | LockSlot, Field(discriminator="type")]


class PatchError(ValueError):
    pass


OSM_ID = re.compile(r"^osm:(node|way|relation)/\d{1,12}$")


def trusted_place(sent: PlaceRef, known: dict[str, PlaceRef], city: City) -> PlaceRef:
    """Never store a client-supplied place as-is: reuse our own copy, or keep only checked identity + position."""
    if sent.place_id in known:
        return known[sent.place_id]
    if not OSM_ID.match(sent.place_id):
        raise PatchError("unknown place id")
    if haversine_m((sent.lat, sent.lng), city.point) > 60_000:
        raise PatchError("that place is too far from this day's city")
    return PlaceRef(
        place_id=sent.place_id,
        name=sent.name.strip()[:120] or "Place",
        category=sent.category[:40],
        lat=sent.lat,
        lng=sent.lng,
        city=city.name,
    )  # no URLs, hours or tags from the client


def _find(it: Itinerary, slot_id: str) -> tuple[int, int]:
    for di, d in enumerate(it.days):
        for si, s in enumerate(d.slots):
            if s.id == slot_id:
                return di, si
    raise PatchError(f"no slot {slot_id}")


def _stop(s: Slot, duration: int | None = None) -> PlannedStop:
    assert s.place
    return PlannedStop(
        place_id=s.place.place_id,
        kind="meal" if s.kind == "meal" else "activity",
        duration_min=duration or minutes_between(s.start, s.end),
        est_cost=s.cost or 0,
        description=s.description,
        tips=s.tips,
    )


async def apply_op(it: Itinerary, op: PatchOp, tools) -> Itinerary:  # tools: agents.tools.Tools
    if it.context is None:
        raise PatchError("this itinerary can't be edited (no planning context)")
    it = it.model_copy(deep=True)
    ctx = it.context
    assert ctx is not None  # checked above; the deep copy keeps it
    entries: list[list[tuple[PlannedStop, Slot]]] = [[(_stop(s), s) for s in d.slots if s.place] for d in it.days]
    places = {p.place_id: p for ps in ctx.candidates.values() for p in ps}
    places |= {s.place.place_id: s.place for d in it.days for s in d.slots if s.place}
    touched: set[int] = set()

    if isinstance(op, AddSlot):
        if not 0 <= op.day < len(it.days):
            raise PatchError("no such day")
        place = trusted_place(op.place, places, ctx.cities[ctx.windows[op.day].city])
        slot = Slot(id="new", start=time(0), end=time(0), kind=op.kind, place=place, cost=op.cost, source="user_edit")
        stop = PlannedStop(
            place_id=place.place_id,
            kind=op.kind,
            duration_min=op.duration_min,
            est_cost=op.cost,
            description="Added by you",
            tips=[],
        )
        entries[op.day].insert(max(0, min(op.index, len(entries[op.day]))), (stop, slot))
        places[place.place_id] = place
        touched.add(op.day)
    else:
        di, si = _find(it, op.slot_id)
        stop, slot = entries[di][si]
        if isinstance(op, MoveSlot):
            if not 0 <= op.to_day < len(it.days):
                raise PatchError("no such day")
            entries[di].pop(si)
            entries[op.to_day].insert(max(0, min(op.to_index, len(entries[op.to_day]))), (stop, slot))
            touched |= {di, op.to_day}
        elif isinstance(op, RemoveSlot):
            if slot.locked:
                raise PatchError("unlock the stop before removing it")
            entries[di].pop(si)
            touched.add(di)
        elif isinstance(op, LockSlot):
            slot.locked = op.locked  # no re-timing needed
        elif isinstance(op, UpdateSlot):
            if op.duration_min:
                entries[di][si] = (_stop(slot, op.duration_min), slot)
            if op.pinned_start or op.clear_pin:
                slot.pinned_start = None if op.clear_pin else op.pinned_start
            if op.notes is not None:
                slot.notes = op.notes or None
            touched.add(di)

    b = it.brief
    must_ids = {v for v in ctx.must_visit.values() if v}

    async def reschedule(di: int) -> None:
        w = ctx.windows[di]
        city = ctx.cities[w.city]
        old = it.days[di]
        extras = {s.place.place_id: s for _, s in entries[di] if s.place}
        legs = leg_context(b, city, ctx.usd_rate, ctx.offsets.get(w.city, 0), old.weather, len(ctx.windows))
        draft = DayDraft(day_index=di, theme=old.theme, stops=[st for st, _ in entries[di]])
        it.days[di] = await schedule_day(
            tools, w, draft, places, stay_for(it.stays, w, city), legs, must_ids, b.pace, old.weather, extras
        )

    await asyncio.gather(*(reschedule(di) for di in sorted(touched)))
    return assemble(b, it.legs, it.stays, it.days, ctx)

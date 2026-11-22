"""Turns an ordered list of stops into an hour-by-hour day. Timing is computed, never guessed by the LLM."""

from datetime import datetime, time, timedelta

from opening_hours import OpeningHours

from agents.legs import LegContext, Point, build_leg
from agents.schemas import Day, DayDraft, DayWindow, PlaceRef, Slot, SlotSource, Stay, Weather

DAY_START = {"relaxed": time(10, 0), "balanced": time(9, 0), "packed": time(8, 30)}
MEAL_EARLIEST = (time(12, 0), time(19, 0))  # lunch, dinner
MAX_OPENING_WAIT = timedelta(minutes=90)


def parse_hours(raw: str | None) -> OpeningHours | None:
    if not raw:
        return None
    try:
        return OpeningHours(raw)
    except Exception:  # OSM opening_hours is free text in practice; unparseable means "unknown"
        return None


def is_open(raw: str | None, at: datetime) -> bool | None:
    oh = parse_hours(raw)
    if oh is None:
        return None
    try:
        return bool(oh.is_open(at))
    except Exception:
        return None


def _opening_wait(raw: str | None, at: datetime) -> datetime:
    """If the place is closed at `at` but opens soon, wait for it."""
    oh = parse_hours(raw)
    if oh is None:
        return at
    try:
        if oh.is_open(at):
            return at
        nxt = oh.next_change(at)
    except Exception:
        return at
    if nxt and nxt - at <= MAX_OPENING_WAIT and oh.is_open(nxt):
        return nxt
    return at


async def schedule_day(
    tools,
    window: DayWindow,
    draft: DayDraft,
    places: dict[str, PlaceRef],
    stay: Stay,
    ctx: LegContext,
    must_visit_ids: set[str],
    pace: str,
    weather: Weather | None,
    extras: dict[str, Slot] | None = None,
) -> Day:
    """`extras` carries what people set on the canvas (lock, pin, notes) from the previous version, by place_id."""
    extras = extras or {}
    seen: dict[str, int] = {}
    now = max(window.earliest, datetime.combine(window.date, DAY_START[pace]))
    prev: Point = stay
    meals = 0
    slots: list[Slot] = []
    unscheduled: list[str] = []
    for stop in draft.stops:
        place = places[stop.place_id]
        if now >= window.latest:
            unscheduled.append(place.name)
            continue
        leg = await build_leg(tools, prev, place, now, ctx)
        start = leg.arrive
        if stop.kind == "meal":
            start = max(start, datetime.combine(window.date, MEAL_EARLIEST[min(meals, 1)]))
            meals += 1
        start = _opening_wait(place.opening_hours, start)
        old = extras.get(place.place_id)
        if old and old.pinned_start:
            start = max(start, datetime.combine(window.date, old.pinned_start))
        if start >= window.latest:
            unscheduled.append(place.name)
            continue
        end = start + timedelta(minutes=max(stop.duration_min, 15))
        warnings = []
        if end.date() > window.date:
            end = datetime.combine(window.date, time(23, 59))
            warnings.append("runs past midnight")
        k = seen[place.place_id] = seen.get(place.place_id, -1) + 1
        source: SlotSource = "must_visit" if place.place_id in must_visit_ids else "suggested"
        if old and old.source == "user_edit":
            source = "user_edit"
        slots.append(
            Slot(
                # stable across reorders, so canvas ops and locks keep pointing at the same stop
                id=f"d{window.index}:{place.place_id}" + (f"#{k}" if k else ""),
                start=start.time(),
                end=end.time(),
                kind=stop.kind,
                place=place,
                cost=round(stop.est_cost, 2),
                source=source,
                locked=old.locked if old else False,
                pinned_start=old.pinned_start if old else None,
                notes=old.notes if old else None,
                description=stop.description,
                tips=stop.tips,
                booking=place.website,
                leg_in=leg,
                warnings=warnings,
            )
        )
        now, prev = end, place
    leg_home = await build_leg(tools, prev, stay, now, ctx) if slots else None
    subtotal = sum(s.cost or 0 for s in slots) + sum((s.leg_in.cost or 0) for s in slots if s.leg_in)
    subtotal += (leg_home.cost or 0) if leg_home else 0
    return Day(
        date=window.date,
        city=window.city,
        theme=draft.theme,
        slots=slots,
        leg_home=leg_home,
        unscheduled=unscheduled,
        weather=weather,
        subtotal=round(subtotal, 2),
    )

"""Deterministic checks (PRD §6.4). Each issue names the node that can fix it."""

from datetime import datetime, timedelta

from agents.scheduler import DayWindow, is_open
from agents.schemas import Itinerary, TripBrief, ValidationIssue, ValidationReport

MAX_ACTIVITIES = {"relaxed": 3, "balanced": 5, "packed": 7}


def validate(it: Itinerary, windows: list[DayWindow], must_visit: dict[str, str | None]) -> ValidationReport:
    """`must_visit` maps each name the user gave to the resolved place_id (None if it couldn't be found)."""
    brief: TripBrief = it.brief
    issues: list[ValidationIssue] = []

    def add(code: str, msg: str, owner="day_plan", severity="error", day=None, slot=None) -> None:
        issues.append(
            ValidationIssue(code=code, severity=severity, message=msg, owner=owner, day_index=day, slot_id=slot)
        )

    seen: dict[str, int] = {}
    for w, day in zip(windows, it.days, strict=True):
        prev_end = None
        activities = 0
        for s in day.slots:
            start, end = datetime.combine(day.date, s.start), datetime.combine(day.date, s.end)
            if prev_end and start < prev_end:
                add(
                    "overlap",
                    f"{s.id} starts before the previous stop ends",
                    owner="schedule",
                    day=w.index,
                    slot=s.id,
                )
            prev_end = end
            if s.kind == "activity":
                activities += 1
            if not s.place:
                continue
            if s.place.place_id in seen and seen[s.place.place_id] != w.index:
                add(
                    "duplicate",
                    f"{s.place.name} is already on day {seen[s.place.place_id] + 1}",
                    day=w.index,
                    slot=s.id,
                )
            seen.setdefault(s.place.place_id, w.index)
            if is_open(s.place.opening_hours, start) is False:
                add(
                    "closed",
                    f"{s.place.name} is closed at {s.start:%H:%M} on {day.date:%a} (hours: {s.place.opening_hours})",
                    day=w.index,
                    slot=s.id,
                )
            elif is_open(s.place.opening_hours, end - timedelta(minutes=1)) is False:
                add(
                    "closes_early",
                    f"{s.place.name} closes before the planned visit ends ({s.end:%H:%M})",
                    severity="warning",
                    day=w.index,
                    slot=s.id,
                )
        limit = MAX_ACTIVITIES[brief.pace] if w.hours >= 8 else max(1, round(MAX_ACTIVITIES[brief.pace] * w.hours / 10))
        if activities > limit:
            add(
                "too_many",
                f"day {w.index + 1} has {activities} activities; {brief.pace} pace allows {limit}",
                day=w.index,
            )
        if day.unscheduled:
            add(
                "didnt_fit",
                f"day {w.index + 1}: {', '.join(day.unscheduled)} did not fit before {w.latest:%H:%M}; "
                "drop them or move them to another day",
                day=w.index,
            )
        last = day.leg_home.arrive if day.leg_home else prev_end
        if last and last > w.latest:
            add(
                "too_long",
                f"day {w.index + 1} ends at {last:%H:%M}, after the {w.latest:%H:%M} limit (transport or check-out)",
                day=w.index,
            )
        meals = sum(s.kind == "meal" for s in day.slots)
        if w.hours >= 10 and meals < 2:
            add(
                "meals",
                f"day {w.index + 1} has {meals} meal(s); add lunch and dinner",
                severity="warning",
                day=w.index,
            )

    planned = {s.place.place_id for d in it.days for s in d.slots if s.place}
    for name, pid in must_visit.items():
        if pid is None:
            add("must_visit_unresolved", f"couldn't find '{name}' on the map", severity="warning")
        elif pid not in planned:
            add("must_visit_missing", f"must-visit '{name}' ({pid}) is not in the plan")

    if brief.budget_pp is not None and it.total_pp > brief.budget_pp:
        fixed = it.cost_breakdown.get("transport", 0) + it.cost_breakdown.get("lodging", 0)
        over = it.total_pp - brief.budget_pp
        if fixed > brief.budget_pp:
            add(
                "over_budget_fixed",
                f"transport + lodging alone ({fixed:.0f} {brief.currency}) exceed the "
                f"{brief.budget_pp:.0f} {brief.currency} budget",
                owner="lodging",
                severity="warning",
            )
        else:
            add(
                "over_budget",
                f"total {it.total_pp:.0f} {brief.currency} is {over:.0f} over the budget: "
                "cut paid activities or pick cheaper meals",
            )
    return ValidationReport(issues=issues)

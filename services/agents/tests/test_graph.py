"""The whole graph, offline: fake LLM + fake tools. Proves wiring, the fix loop and the output contract."""

import re
from datetime import timedelta

from agents.graph import build_graph
from agents.schemas import DayDraft, DayPlanDraft, Itinerary, PlannedStop, TripBrief
from tests.fakes import FakeLLM, FakeTools, lisbon_brief

SIGHT_IDS = [f"osm:node/{i}" for i in (1, 2, 3, 5, 6, 7, 8)]
FOOD_IDS = ["osm:node/50", "osm:node/51", "osm:node/52", "osm:node/53"]


def stop(pid: str, kind="activity", minutes=60, cost=10.0) -> PlannedStop:
    return PlannedStop(place_id=pid, kind=kind, duration_min=minutes, est_cost=cost, description="", tips=[])


def day_indexes(prompt: str) -> list[int]:
    return [int(x) for x in re.findall(r"day_index (\d+)", prompt)]


def sensible_plan(prompt: str) -> DayPlanDraft:
    days, sights, food = [], iter(SIGHT_IDS), iter(FOOD_IDS * 3)
    for i in day_indexes(prompt):
        stops = [stop(next(sights, SIGHT_IDS[0])), stop(next(food), "meal", 75, 25.0), stop(next(sights, SIGHT_IDS[1]))]
        days.append(DayDraft(day_index=i, theme=f"Day {i}", stops=stops))
    return DayPlanDraft(days=days)


async def run(llm: FakeLLM, **state) -> dict:
    tools = FakeTools()
    return await build_graph().ainvoke(state, config={"configurable": {"tools": tools, "llm": llm}})


async def test_plans_a_trip_end_to_end():
    brief = lisbon_brief(travellers=2, must_visit=["Cervejaria Ramiro"])
    llm = FakeLLM({TripBrief: lambda _: brief, DayPlanDraft: sensible_plan})
    out = await run(llm, request="3 nights in Lisbon, eat at Cervejaria Ramiro")

    it: Itinerary = out["itinerary"]
    assert [p[0] for p in llm.prompts] == ["TripBrief", "DayPlanDraft"]  # one city: no route-planner call
    assert len(it.days) == brief.nights + 1 and len(it.stays) == 1 and it.stays[0].cost_is_estimate
    assert it.stays[0].check_in == brief.start and it.stays[0].check_out == brief.end
    assert out["must_visit"] == {"Cervejaria Ramiro": "osm:node/51"}
    planned = [s for d in it.days for s in d.slots]
    assert all(s.leg_in and s.leg_in.polyline for s in planned)  # every stop says how to get there
    for d in it.days:  # times only move forward within a day
        times = [(s.start, s.end) for s in d.slots]
        assert all(a[1] <= b[0] for a, b in zip(times, times[1:], strict=False))
    assert sum(it.cost_breakdown.values()) == it.total_pp
    assert "Map data © OpenStreetMap contributors (ODbL)" in it.attributions


async def test_validator_feedback_loop_fixes_the_plan():
    brief = lisbon_brief(pace="relaxed")
    calls = []

    def planner(prompt: str) -> DayPlanDraft:
        calls.append(prompt)
        if len(calls) == 1:  # first attempt crams 6 sights into day 0
            return DayPlanDraft(days=[DayDraft(day_index=0, theme="too much", stops=[stop(p) for p in SIGHT_IDS[:6]])])
        return sensible_plan(prompt)

    out = await run(FakeLLM({DayPlanDraft: planner}), brief=brief)
    assert len(calls) == 2
    assert "relaxed pace allows" in calls[1]  # the error was fed back to the planner
    assert out["itinerary"].validation.ok and out["attempts"] == 1


async def test_gives_up_after_two_fix_rounds():
    def stubborn(prompt: str) -> DayPlanDraft:
        return DayPlanDraft(days=[DayDraft(day_index=0, theme="", stops=[stop(p) for p in SIGHT_IDS[:6]])])

    out = await run(FakeLLM({DayPlanDraft: stubborn}), brief=lisbon_brief(pace="relaxed"))
    assert out["attempts"] == 3 and not out["itinerary"].validation.ok  # 1 try + 2 fixes, then returns with warnings


async def test_rejects_unknown_ids_and_repeats():
    def sloppy(prompt: str) -> DayPlanDraft:
        return DayPlanDraft(
            days=[
                DayDraft(day_index=0, theme="", stops=[stop("osm:node/999"), stop(SIGHT_IDS[0])]),
                DayDraft(day_index=1, theme="", stops=[stop(SIGHT_IDS[0]), stop(SIGHT_IDS[1])]),
            ]
        )

    out = await run(FakeLLM({DayPlanDraft: sloppy}), brief=lisbon_brief())
    ids = [[s.place.place_id for s in d.slots if s.place] for d in out["itinerary"].days]
    assert ids[0] == [SIGHT_IDS[0]] and ids[1] == [SIGHT_IDS[1]]


async def test_checkout_day_without_departure_ends_at_17():
    brief = lisbon_brief()
    brief = brief.model_copy(update={"end": brief.start + timedelta(days=1)})
    out = await run(FakeLLM({DayPlanDraft: sensible_plan}), brief=brief)
    windows = out["windows"]
    assert windows[-1].latest.hour == 17  # check-out day with no known departure ends early

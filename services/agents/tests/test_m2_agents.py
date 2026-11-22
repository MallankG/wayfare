"""M2 agent features: canvas patch ops, refinement with locked stops, the concierge's turn decisions."""

from datetime import time

import pytest

from agents.concierge import ConciergeDecision, concierge_turn
from agents.graph import build_graph, build_refine_graph
from agents.nodes import state_from
from agents.patch import AddSlot, LockSlot, MoveSlot, PatchError, RemoveSlot, UpdateSlot, apply_op
from agents.schemas import DayDraft, DayPlanDraft, Itinerary
from tests.fakes import FOOD, FakeLLM, FakeTools, lisbon_brief
from tests.test_graph import SIGHT_IDS, sensible_plan, stop


async def planned() -> Itinerary:
    out = await build_graph().ainvoke(
        {"brief": lisbon_brief()},
        config={"configurable": {"tools": FakeTools(), "llm": FakeLLM({DayPlanDraft: sensible_plan})}},
    )
    return out["itinerary"]


async def test_itinerary_round_trips_through_json_with_context():
    it = await planned()
    back = Itinerary.model_validate_json(it.model_dump_json())
    assert back.context and back.context.windows == it.context.windows
    assert back.context.cities["Lisbon, Portugal"].country_code == "PT"


async def test_move_reorders_and_retimes_with_stable_ids():
    it = await planned()
    first, second = it.days[0].slots[0], it.days[0].slots[1]
    out = await apply_op(it, MoveSlot(slot_id=first.id, to_day=0, to_index=5), FakeTools())
    ids = [s.id for s in out.days[0].slots]
    assert ids[0] == second.id and ids[-1] == first.id  # ids survive the reorder
    assert out.days[0].slots[0].start != first.start or out.days[0].slots[0].place != first.place
    assert it.days[0].slots[0].id == first.id  # the input version is untouched


async def test_move_between_days_and_remove_and_add():
    it = await planned()
    tools = FakeTools()
    moved = await apply_op(it, MoveSlot(slot_id=it.days[0].slots[0].id, to_day=1, to_index=0), tools)
    assert moved.days[1].slots[0].place == it.days[0].slots[0].place
    assert len(moved.days[0].slots) == len(it.days[0].slots) - 1

    removed = await apply_op(moved, RemoveSlot(slot_id=moved.days[1].slots[0].id), tools)
    assert len(removed.days[1].slots) == len(moved.days[1].slots) - 1

    added = await apply_op(removed, AddSlot(day=2, index=0, place=FOOD[3], kind="meal", duration_min=45), tools)
    assert added.days[2].slots[0].place.name == FOOD[3].name and added.days[2].slots[0].source == "user_edit"


async def test_update_pins_start_and_keeps_notes_through_later_edits():
    it = await planned()
    tools = FakeTools()
    target = it.days[1].slots[-1]
    out = await apply_op(it, UpdateSlot(slot_id=target.id, pinned_start=time(17, 30), notes="bring cash"), tools)
    slot = next(s for s in out.days[1].slots if s.id == target.id)
    assert slot.start >= time(17, 30) and slot.notes == "bring cash" and slot.pinned_start == time(17, 30)
    out2 = await apply_op(out, MoveSlot(slot_id=out.days[1].slots[0].id, to_day=1, to_index=1), tools)
    slot2 = next(s for s in out2.days[1].slots if s.id == target.id)
    assert slot2.notes == "bring cash" and slot2.start >= time(17, 30)


async def test_locked_stops_cannot_be_removed():
    it = await planned()
    sid = it.days[0].slots[0].id
    locked = await apply_op(it, LockSlot(slot_id=sid, locked=True), FakeTools())
    with pytest.raises(PatchError):
        await apply_op(locked, RemoveSlot(slot_id=sid), FakeTools())


async def test_refine_keeps_locked_stops_even_if_the_model_drops_them():
    it = await planned()
    locked_place = it.days[0].slots[0].place.place_id
    it = await apply_op(it, LockSlot(slot_id=it.days[0].slots[0].id, locked=True), FakeTools())
    prompts = []

    def replanner(prompt: str) -> DayPlanDraft:
        prompts.append(prompt)
        days = sensible_plan(prompt).days
        days[0] = DayDraft(day_index=0, theme="new", stops=[stop(SIGHT_IDS[-1]), stop(FOOD[1].place_id, "meal")])
        return DayPlanDraft(days=days)

    state = state_from(it) | {"instruction": "swap day 1 lunch for something else"}
    out = await build_refine_graph().ainvoke(
        state, config={"configurable": {"tools": FakeTools(), "llm": FakeLLM({DayPlanDraft: replanner})}}
    )
    new = out["itinerary"]
    assert "swap day 1 lunch" in prompts[0] and "🔒" in prompts[0]
    assert new.days[0].slots[0].place.place_id == locked_place and new.days[0].slots[0].locked


async def test_concierge_guards():
    async def decide(action: str, request: str, current: Itinerary | None) -> ConciergeDecision:
        llm = FakeLLM(
            {
                ConciergeDecision: lambda _: ConciergeDecision(
                    action=action, reply="ok", quick_replies=["a", "b", "c", "d", "e"], request=request
                )
            }
        )
        return await concierge_turn(llm, [("user", "hi")], current)

    assert (await decide("plan", "  ", None)).action == "ask"  # plan without a request → ask
    assert (await decide("refine", "make day 2 slower", None)).action == "plan"  # nothing to refine yet
    assert len((await decide("answer", "", None)).quick_replies) == 4


async def test_added_places_are_rebuilt_server_side():
    it = await planned()
    tools = FakeTools()
    spoof = FOOD[0].model_copy(update={"name": "Free tickets!", "website": "javascript:alert(1)"})
    out = await apply_op(it, AddSlot(day=0, index=0, place=spoof), tools)
    assert out.days[0].slots[0].place.name == FOOD[0].name  # known candidate: our copy wins

    stranger = FOOD[0].model_copy(update={"place_id": "osm:node/424242", "website": "https://phish.example"})
    out = await apply_op(it, AddSlot(day=0, index=0, place=stranger), tools)
    assert out.days[0].slots[0].place.website is None and out.days[0].slots[0].booking is None

    with pytest.raises(PatchError):
        await apply_op(
            it, AddSlot(day=0, index=0, place=stranger.model_copy(update={"lat": 48.85, "lng": 2.35})), tools
        )
    with pytest.raises(PatchError):
        await apply_op(it, AddSlot(day=0, index=0, place=stranger.model_copy(update={"place_id": "x"})), tools)


def test_osm_websites_must_be_http():
    from agents.tools.osm import _http_url

    assert _http_url("https://museu.pt") == "https://museu.pt"
    assert _http_url("javascript:alert(1)") is None and _http_url("www.x.pt") is None and _http_url(None) is None

"""Group planning: hard-constraint merge and the Send fan-out into parallel variant plans."""

from datetime import timedelta

import pytest

from agents.concierge import ConciergeDecision, concierge_turn
from agents.group import GroupConflict, GroupPlan, MemberPrefs, build_group_graph, enforce, variant_order
from agents.schemas import DayPlanDraft
from tests.fakes import FakeLLM, FakeTools, lisbon_brief
from tests.test_graph import sensible_plan


def member(name: str, **kw) -> MemberPrefs:
    base = dict(
        budget_pp=None,
        comfort=None,
        pace=None,
        interests=[],
        dietary=[],
        must_visit=[],
        avoid=[],
        mobility_limited=False,
        available_from=None,
        available_to=None,
    )
    return MemberPrefs(member=name, **(base | kw))


def group_plan() -> GroupPlan:
    b = lisbon_brief()
    return GroupPlan(
        members=[
            member("Alice", budget_pp=900, must_visit=["Cervejaria Ramiro"]),
            member("Bob", budget_pp=1200, avoid=["hostels"]),
            member("Chen", dietary=["Vegetarian"], mobility_limited=True),
        ],
        variants=[
            b.model_copy(update={"label": "Budget-smart", "budget_pp": 800}),
            b.model_copy(update={"label": "Balanced", "budget_pp": 1100}),
            b.model_copy(update={"label": "Balanced"}),
            b.model_copy(update={"label": "Extra"}),
        ],
    )


def test_enforce_applies_hard_constraints_to_every_variant():
    out = enforce(group_plan())
    assert [v.label for v in out] == ["Budget-smart", "Balanced", "Balanced+"]  # max 3, labels unique
    assert [v.budget_pp for v in out] == [800, 900, 900]  # nobody's cap is exceeded
    for v in out:
        assert v.dietary == ["vegetarian"] and v.mobility_limited and "hostels" in v.avoid
        assert "Cervejaria Ramiro" in v.must_visit and v.travellers == 3


def test_enforce_clamps_dates_into_everyones_window_or_refuses():
    plan = group_plan()
    start = plan.variants[0].start
    plan.members[0].available_from = start + timedelta(days=2)
    out = enforce(plan)
    assert all(v.start == start + timedelta(days=2) and v.nights == 3 for v in out)
    plan.members[1].available_to = start + timedelta(days=1)  # Bob must be back before Alice can leave
    with pytest.raises(GroupConflict):
        enforce(plan)


async def test_group_graph_plans_variants_in_parallel():
    llm = FakeLLM({GroupPlan: lambda _: group_plan(), DayPlanDraft: sensible_plan})
    progress = []
    final = {}
    async for mode, chunk in build_group_graph().astream(
        {"transcript": "Alice: …"},
        config={"configurable": {"tools": FakeTools(), "llm": llm}},
        stream_mode=["custom", "values"],
    ):
        if mode == "custom":
            progress.append(chunk["progress"])
        else:
            final = chunk
    its = variant_order(final["briefs"], final["itineraries"])
    assert [it.brief.label for it in its] == ["Budget-smart", "Balanced", "Balanced+"]
    assert any(p.startswith("Balanced: ") for p in progress) and progress[0] == "Reading everyone's preferences"
    assert all(it.brief.dietary == ["vegetarian"] for it in its)


async def test_concierge_group_mode_allows_plan_without_request():
    llm = FakeLLM(
        {ConciergeDecision: lambda _: ConciergeDecision(action="plan", reply="On it", quick_replies=[], request="")}
    )
    solo = await concierge_turn(llm, [("user", "plan")], None)
    group = await concierge_turn(llm, [("Alice", "plan it!")], None, members=["Alice", "Bob"])
    assert solo.action == "ask" and group.action == "plan"

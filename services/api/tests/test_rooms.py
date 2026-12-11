"""Web rooms: join by code, who Wayfare answers, group planning into variants, voting, the shared notes."""

from agents.concierge import ConciergeDecision
from agents.group import GroupPlan
from agents.schemas import DayPlanDraft
from test_api import concierge
from tests.fakes import FakeLLM
from tests.test_graph import sensible_plan
from tests.test_group import group_plan


async def room(h) -> tuple[str, dict, dict, str]:
    r = await h.client.post("/rooms", json={"name": "Alice"})
    assert r.status_code == 201 and len(r.json()["code"]) == 7
    alice = {"X-Trip-Key": r.json()["key"]}
    j = await h.client.post("/rooms/join", json={"code": r.json()["code"].lower().replace("-", ""), "name": "Bob"})
    assert j.status_code == 200 and j.json()["trip_id"] == r.json()["trip_id"]
    return r.json()["trip_id"], alice, {"X-Trip-Key": j.json()["key"]}, r.json()["code"]


async def say(h, tid: str, key: dict, text: str):
    r = await h.client.post(f"/trips/{tid}/messages", json={"text": text}, headers=key)
    await h.drain()
    return r


async def test_join_by_code_and_membership(harness):
    tid, alice, bob, code = await room(harness)
    view = (await harness.client.get(f"/trips/{tid}", headers=bob)).json()
    assert [m["name"] for m in view["members"]] == ["Alice", "Bob"]
    assert view["me"]["name"] == "Bob" and view["me"]["role"] == "member" and view["trip"]["code"] == code
    assert (await harness.client.post("/rooms/join", json={"code": "ZZZ-ZZZ", "name": "Eve"})).status_code == 404
    assert (await harness.client.post(f"/trips/{tid}/code", headers=bob)).status_code == 403  # organiser only
    new = (await harness.client.post(f"/trips/{tid}/code", headers=alice)).json()["code"]
    assert new != code
    assert (await harness.client.post("/rooms/join", json={"code": code, "name": "Eve"})).status_code == 404


async def test_room_chat_only_wakes_wayfare_when_addressed(harness):
    tid, alice, bob, _ = await room(harness)
    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("answer")})
    r = await say(harness, tid, bob, "I'd love Lisbon, €900 max, I'm vegetarian")
    assert r.json() == {"run_id": None}  # friends talking: no agent turn
    r = await say(harness, tid, alice, "@wayfare what do you think?")
    assert r.json()["run_id"]
    msgs = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()["messages"]
    assert [(m["author"], m["role"]) for m in msgs[-3:]] == [
        ("Bob", "user"),
        ("Alice", "user"),
        ("Wayfare", "assistant"),
    ]
    live = [e for t, e in harness.deps["live"].published if t == tid and e["type"] == "message"]
    assert [e["author"] for e in live] == ["Bob", "Alice", "Wayfare"]  # everyone in the room saw it live


async def test_group_plan_vote_and_auto_choose(harness):
    tid, alice, bob, _ = await room(harness)
    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("plan"), GroupPlan: lambda _: group_plan(), DayPlanDraft: sensible_plan}
    )
    await say(harness, tid, alice, "@wayfare plan it!")
    view = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()
    labels = [v["label"] for v in view["variants"]]
    assert labels == ["Budget-smart", "Balanced", "Balanced+"] and view["itinerary"] is None
    assert view["messages"][-1]["variants"] == [v["id"] for v in view["variants"]]

    first = view["variants"][1]["id"]
    r = await harness.client.post(f"/trips/{tid}/variants/{first}/vote", headers=alice)
    assert [v["votes"] for v in r.json()["variants"]][1] == ["Alice"]
    view = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()
    assert view["itinerary"] is None  # 1 of 2 is not a majority
    await harness.client.post(f"/trips/{tid}/variants/{first}/vote", headers=bob)
    view = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()
    assert view["itinerary"]["id"] == first and view["variants"] == []
    assert "We're going with Balanced" in view["messages"][-1]["text"]
    assert (await harness.client.post(f"/trips/{tid}/variants/{first}/vote", headers=bob)).status_code == 409


async def test_organiser_can_choose_and_canvas_edits_the_choice(harness):
    tid, alice, bob, _ = await room(harness)
    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("plan"), GroupPlan: lambda _: group_plan(), DayPlanDraft: sensible_plan}
    )
    await say(harness, tid, alice, "@wayfare plan")
    variants = (await harness.client.get(f"/trips/{tid}", headers=bob)).json()["variants"]
    pick = variants[0]["id"]
    assert (await harness.client.post(f"/trips/{tid}/variants/{pick}/choose", headers=bob)).status_code == 403
    assert (await harness.client.post(f"/trips/{tid}/variants/{pick}/choose", headers=alice)).status_code == 200
    it = (await harness.client.get(f"/trips/{tid}", headers=bob)).json()["itinerary"]
    slot = it["data"]["days"][0]["slots"][0]["id"]
    r = await harness.client.patch(
        f"/trips/{tid}/itinerary",
        headers=bob,
        json={"base_version": 1, "op": {"type": "lock_slot", "slot_id": slot, "locked": True}},
    )
    assert r.status_code == 200 and r.json()["id"] == pick and r.json()["version"] == 2


async def test_shared_notes_compare_and_swap(harness):
    tid, alice, bob, _ = await room(harness)
    r = await harness.client.put(f"/trips/{tid}/notes", headers=alice, json={"base_version": 0, "text": "Packing:"})
    assert r.json() == {"text": "Packing:", "version": 1}
    stale = await harness.client.put(f"/trips/{tid}/notes", headers=bob, json={"base_version": 0, "text": "mine"})
    assert stale.status_code == 409 and stale.json()["detail"]["text"] == "Packing:"
    assert (
        await harness.client.put(
            f"/trips/{tid}/notes", headers=bob, json={"base_version": 1, "text": "Packing: adapters"}
        )
    ).json()["version"] == 2
    events = [e for t, e in harness.deps["live"].published if t == tid and e["type"] == "notes"]
    assert [e["by"] for e in events] == ["Alice", "Bob"]


async def test_group_conflict_is_explained(harness):
    from datetime import timedelta

    tid, alice, _, _ = await room(harness)
    plan = group_plan()
    start = plan.variants[0].start
    plan.members[0].available_from = start + timedelta(days=5)
    plan.members[1].available_to = start
    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("plan"), GroupPlan: lambda _: plan})
    await say(harness, tid, alice, "@wayfare plan")
    last = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()["messages"][-1]
    assert last["error"] and "no dates that work for everyone" in last["text"]


async def test_single_option_needs_no_vote(harness):
    tid, alice, _, _ = await room(harness)
    one = group_plan()
    one.variants = one.variants[:1]
    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("plan"), GroupPlan: lambda _: one, DayPlanDraft: sensible_plan}
    )
    await say(harness, tid, alice, "@wayfare plan")
    view = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()
    assert view["variants"] == [] and view["itinerary"]["label"] == "Budget-smart"


async def test_message_sent_while_busy_gets_a_follow_up_turn(harness):
    import asyncio

    tid, alice, bob, _ = await room(harness)
    release = asyncio.Event()
    seen: list[str] = []

    async def slow(prompt: str) -> ConciergeDecision:
        seen.append(prompt)
        if len(seen) == 1:
            await release.wait()
        return concierge("answer")(prompt)

    harness.deps["llm"] = FakeLLM({ConciergeDecision: slow})
    first = await harness.client.post(f"/trips/{tid}/messages", json={"text": "@wayfare hi"}, headers=alice)
    second = await harness.client.post(f"/trips/{tid}/messages", json={"text": "@wayfare and me?"}, headers=bob)
    assert first.json()["run_id"] and second.status_code == 202 and second.json()["run_id"] is None
    release.set()
    for _ in range(3):
        await harness.drain()
    assert len(seen) == 2 and "and me?" in seen[1]  # Bob's question was answered by a follow-up turn


async def test_rate_limits_per_client(harness, monkeypatch):
    from api import limits

    monkeypatch.setitem(limits.LIMITS, "join", (3, 60))
    codes = [
        (await harness.client.post("/rooms/join", json={"code": "ZZZ-ZZZ", "name": "x"})).status_code for _ in range(4)
    ]
    assert codes == [404, 404, 404, 429]  # guessing room codes stops after the limit
    r = await harness.client.post("/rooms/join", json={"code": "ZZZ-ZZZ", "name": "x"})
    assert r.status_code == 429 and r.headers["retry-after"] == "60"

    monkeypatch.setenv("TRUST_PROXY", "1")  # behind a proxy each real client gets its own budget
    r = await harness.client.post(
        "/rooms/join", json={"code": "ZZZ-ZZZ", "name": "x"}, headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.1"}
    )
    assert r.status_code == 404


async def test_organiser_locks_room_removes_members_and_codes_expire(harness):
    from datetime import timedelta

    from sqlalchemy import update

    from api.db import Trip, now

    tid, alice, bob, code = await room(harness)
    bob_id = (await harness.client.get(f"/trips/{tid}", headers=bob)).json()["me"]["id"]

    assert (await harness.client.put(f"/trips/{tid}/lock", json={"locked": True}, headers=bob)).status_code == 403
    assert (await harness.client.put(f"/trips/{tid}/lock", json={"locked": True}, headers=alice)).json() == {
        "locked": True
    }
    assert (await harness.client.get(f"/trips/{tid}", headers=alice)).json()["trip"]["locked"] is True
    r = await harness.client.post("/rooms/join", json={"code": code, "name": "Eve"})
    assert r.status_code == 423  # locked: members stay, newcomers can't join
    await harness.client.put(f"/trips/{tid}/lock", json={"locked": False}, headers=alice)

    assert (await harness.client.delete(f"/trips/{tid}/members/{bob_id}", headers=bob)).status_code == 403
    me = (await harness.client.get(f"/trips/{tid}", headers=alice)).json()["me"]["id"]
    assert (await harness.client.delete(f"/trips/{tid}/members/{me}", headers=alice)).status_code == 409
    assert (await harness.client.delete(f"/trips/{tid}/members/{bob_id}", headers=alice)).status_code == 200
    assert (await harness.client.post(f"/trips/{tid}/messages", json={"text": "hi"}, headers=bob)).status_code == 403
    removed = [e for t, e in harness.deps["live"].published if t == tid and e["type"] == "member_removed"]
    assert removed and removed[-1]["member_id"] == bob_id  # open sockets for Bob close on this event
    names = [m["name"] for m in (await harness.client.get(f"/trips/{tid}", headers=alice)).json()["members"]]
    assert names == ["Alice"]

    async with harness.deps["sessions"]() as s:  # 31 days with no messages and no new code: the code expires
        await s.execute(update(Trip).where(Trip.id == tid).values(code_set_at=now() - timedelta(days=31)))
        from api.db import Message

        await s.execute(update(Message).where(Message.trip_id == tid).values(created_at=now() - timedelta(days=31)))
        await s.execute(update(Trip).where(Trip.id == tid).values(created_at=now() - timedelta(days=31)))
        await s.commit()
    assert (await harness.client.post("/rooms/join", json={"code": code, "name": "Eve"})).status_code == 410
    fresh = (await harness.client.post(f"/trips/{tid}/code", headers=alice)).json()["code"]
    assert (await harness.client.post("/rooms/join", json={"code": fresh, "name": "Eve"})).status_code == 200

"""API end to end with the offline fakes: chat → plan → canvas edits → undo → share → PDF."""

import json

from agents.concierge import ConciergeDecision
from agents.schemas import DayPlanDraft, TripBrief
from tests.fakes import FakeLLM, lisbon_brief
from tests.test_graph import sensible_plan


def concierge(action: str, request: str = ""):
    return lambda _: ConciergeDecision(action=action, reply=f"[{action}]", quick_replies=["Yes"], request=request)


async def new_trip(h) -> tuple[str, dict]:
    r = await h.client.post("/trips")
    assert r.status_code == 201
    body = r.json()
    return body["trip_id"], {"X-Trip-Key": body["key"]}


async def say(h, tid: str, key: dict, text: str) -> list[dict]:
    r = await h.client.post(f"/trips/{tid}/messages", json={"text": text}, headers=key)
    assert r.status_code == 202, r.text
    await h.drain()
    sse = await h.client.get(f"/runs/{r.json()['run_id']}/events")
    return [json.loads(line[6:]) for line in sse.text.splitlines() if line.startswith("data: ")]


async def plan(h) -> tuple[str, dict]:
    tid, key = await new_trip(h)
    h.deps["llm"] = FakeLLM(
        {
            ConciergeDecision: concierge("plan", "3 nights in Lisbon"),
            TripBrief: lambda _: lisbon_brief(),
            DayPlanDraft: sensible_plan,
        }
    )
    await say(h, tid, key, "3 nights in Lisbon please")
    return tid, key


async def test_auth(harness):
    tid, key = await new_trip(harness)
    assert (await harness.client.get(f"/trips/{tid}")).status_code == 403
    assert (await harness.client.get(f"/trips/{tid}", headers={"X-Trip-Key": "wrong"})).status_code == 403
    assert (await harness.client.get("/trips/nope", headers=key)).status_code == 404
    r = await harness.client.get(f"/trips/{tid}", headers=key)
    assert r.json()["mode"] == "edit" and r.json()["messages"][0]["role"] == "assistant"


async def test_chat_asks_then_plans_and_streams_progress(harness):
    tid, key = await new_trip(harness)
    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("ask")})
    events = await say(harness, tid, key, "I want a holiday")
    assert [e["type"] for e in events] == ["progress", "message", "done"]

    harness.deps["llm"] = FakeLLM(
        {
            ConciergeDecision: concierge("plan", "3 nights in Lisbon"),
            TripBrief: lambda _: lisbon_brief(),
            DayPlanDraft: sensible_plan,
        }
    )
    events = await say(harness, tid, key, "Lisbon, 3 nights next month")
    types = [e["type"] for e in events]
    assert types[0] == "progress" and "itinerary" in types and types[-1] == "done"
    assert any(e.get("step") == "Planning each day" for e in events)
    trip = (await harness.client.get(f"/trips/{tid}", headers=key)).json()
    assert trip["itinerary"]["version"] == 1 and trip["trip"]["title"] == "Lisbon"
    assert trip["active_run"] is None and trip["messages"][-1]["itinerary_id"] == trip["itinerary"]["id"]


async def test_one_run_at_a_time(harness):
    import asyncio

    tid, key = await new_trip(harness)
    release = asyncio.Event()

    async def slow(_: str) -> ConciergeDecision:
        await release.wait()
        return concierge("ask")(_)

    harness.deps["llm"] = FakeLLM({ConciergeDecision: slow})
    r1 = await harness.client.post(f"/trips/{tid}/messages", json={"text": "a"}, headers=key)
    r2 = await harness.client.post(f"/trips/{tid}/messages", json={"text": "b"}, headers=key)
    assert r1.json()["run_id"] and r2.status_code == 202 and r2.json()["run_id"] is None  # queued as a follow-up
    release.set()
    for _ in range(3):
        await harness.drain()
    async with harness.deps["sessions"]() as s:
        from sqlalchemy import func, select

        from api.db import Run

        assert await s.scalar(select(func.count()).select_from(Run).where(Run.trip_id == tid)) == 2  # one at a time


async def test_failed_turn_reports_error(harness):
    tid, key = await new_trip(harness)
    harness.deps["llm"] = FakeLLM({})  # no handler → raises inside the job
    events = await say(harness, tid, key, "hello")
    assert events[-1]["type"] == "error"
    trip = (await harness.client.get(f"/trips/{tid}", headers=key)).json()
    assert trip["messages"][-1]["error"] is True and trip["active_run"] is None


async def test_canvas_edit_conflict_and_undo(harness):
    tid, key = await plan(harness)
    it = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["itinerary"]
    slot = it["data"]["days"][0]["slots"][0]["id"]
    op = {"type": "move_slot", "slot_id": slot, "to_day": 1, "to_index": 0}
    r = await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": 1, "op": op}, headers=key)
    assert r.status_code == 200 and r.json()["version"] == 2
    assert r.json()["data"]["days"][1]["slots"][0]["place"]["place_id"] in slot

    stale = await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": 1, "op": op}, headers=key)
    assert stale.status_code == 409 and stale.json()["detail"]["itinerary"]["version"] == 2

    bad = {"type": "remove_slot", "slot_id": "nope"}
    assert (
        await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": 2, "op": bad}, headers=key)
    ).status_code == 422

    undo = await harness.client.post(
        f"/trips/{tid}/itinerary/restore", json={"base_version": 2, "version": 1}, headers=key
    )
    assert undo.json()["version"] == 3 and undo.json()["data"]["days"][0]["slots"][0]["id"] == slot
    hist = (await harness.client.get(f"/trips/{tid}/itinerary/versions", headers=key)).json()
    assert [(v["version"], v["author"], v["op"]["type"]) for v in hist] == [
        (3, "user", "restore"),
        (2, "user", "move_slot"),
        (1, "agent", "plan"),
    ]


async def test_refine_creates_an_agent_version(harness):
    tid, key = await plan(harness)
    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("refine", "make day 2 slower"), DayPlanDraft: sensible_plan}
    )
    events = await say(harness, tid, key, "make day 2 slower")
    assert any(e.get("step") == "Changing the plan" for e in events)
    hist = (await harness.client.get(f"/trips/{tid}/itinerary/versions", headers=key)).json()
    assert hist[0]["op"] == {"type": "refine", "instruction": "make day 2 slower"}


async def test_share_link_is_read_only_and_pdf_is_cached(harness):
    tid, key = await plan(harness)
    share = (await harness.client.get(f"/trips/{tid}/share", headers=key)).json()
    view = await harness.client.get(f"/trips/{tid}", params={"sig": share["sig"]})
    assert view.json()["mode"] == "view" and view.json()["messages"] == [] and view.json()["itinerary"]
    op = {"type": "lock_slot", "slot_id": "x", "locked": True}
    assert (
        await harness.client.patch(
            f"/trips/{tid}/itinerary", params={"sig": share["sig"]}, json={"base_version": 1, "op": op}
        )
    ).status_code == 403
    assert (await harness.client.get(f"/trips/{tid}", params={"sig": "forged"})).status_code == 403

    r = await harness.client.get(f"/trips/{tid}/pdf", params={"sig": share["sig"]})
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and f"/print/{tid}?sig=".encode() in r.content
    assert b"&v=1" in r.content  # renders exactly the version it caches
    harness.deps["render_pdf"] = None  # a second export of the same version must come from the cache
    assert (await harness.client.get(f"/trips/{tid}/pdf", headers=key)).status_code == 200


async def test_place_search_prefers_known_candidates(harness):
    tid, key = await plan(harness)
    r = await harness.client.get(f"/trips/{tid}/places", params={"q": "belém", "day": 0}, headers=key)
    assert r.status_code == 200 and r.json()[0]["name"] == "Belém Tower"


async def test_stale_run_does_not_block_chat(harness):
    from datetime import timedelta

    from api.db import Run, now

    tid, key = await new_trip(harness)
    async with harness.deps["sessions"]() as s:
        s.add(Run(trip_id=tid, status="running", created_at=now() - timedelta(hours=1)))
        await s.commit()
    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("ask")})
    events = await say(harness, tid, key, "hello again")
    assert events[-1]["type"] == "done"


async def test_refine_rebases_on_canvas_edits_made_during_the_run(harness):
    tid, key = await plan(harness)
    trip = (await harness.client.get(f"/trips/{tid}", headers=key)).json()
    slot = trip["itinerary"]["data"]["days"][0]["slots"][0]["id"]
    calls = []

    async def planner(prompt: str):
        calls.append(prompt)
        if len(calls) == 1:  # the user locks a stop while the agent is busy
            r = await harness.client.patch(
                f"/trips/{tid}/itinerary",
                headers=key,
                json={"base_version": 1, "op": {"type": "lock_slot", "slot_id": slot, "locked": True}},
            )
            assert r.status_code == 200
        return sensible_plan(prompt)

    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("refine", "make day 2 slower"), DayPlanDraft: planner})
    await say(harness, tid, key, "make day 2 slower")
    hist = (await harness.client.get(f"/trips/{tid}/itinerary/versions", headers=key)).json()
    assert [h["op"]["type"] for h in hist[:2]] == ["refine", "lock_slot"]
    assert len(calls) == 2 and "🔒" in calls[1]  # the refinement was redone on top of the lock
    latest = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["itinerary"]["data"]
    assert latest["days"][0]["slots"][0]["locked"] is True


async def test_settings_fail_closed_without_share_secret(monkeypatch):
    import pytest

    from api.db import Settings

    monkeypatch.delenv("SHARE_SECRET", raising=False)
    monkeypatch.delenv("WAYFARE_ENV", raising=False)
    with pytest.raises(RuntimeError):
        Settings()


async def test_storage_stays_bounded(harness, monkeypatch):
    """Free tiers: 0.5 GB Postgres, 1 GB object storage. History, PDFs and photos can't grow forever."""
    from sqlalchemy import select

    from api import jobs
    from api.db import ItineraryVersion

    monkeypatch.setattr(jobs, "KEEP_VERSIONS", 3)
    tid, key = await plan(harness)
    it = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["itinerary"]
    slot = it["data"]["days"][0]["slots"][0]["id"]
    for v in range(1, 6):  # five canvas edits
        op = {"type": "lock_slot", "slot_id": slot, "locked": v % 2 == 1}
        r = await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": v, "op": op}, headers=key)
        assert r.status_code == 200
    async with harness.deps["sessions"]() as s:
        kept = (await s.execute(select(ItineraryVersion.version).order_by(ItineraryVersion.version))).scalars().all()
    assert kept == [4, 5, 6]  # only the last KEEP_VERSIONS

    for _ in range(2):  # a PDF per version: only the latest is stored (in object storage, not Postgres)
        assert (await harness.client.get(f"/trips/{tid}/pdf", headers=key)).status_code == 200
        op = {"type": "lock_slot", "slot_id": slot, "locked": True}
        await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": 6 + _, "op": op}, headers=key)
    pdfs = [k for k in harness.deps["storage"].objects if k.startswith("exports/itinerary/")]
    assert len(pdfs) == 1 and pdfs[0].endswith("/v7.pdf")

    monkeypatch.setattr(jobs, "MAX_PHOTOS_PER_TRIP", 1)
    files = [("files", ("a.jpg", b"x", "image/jpeg")), ("files", ("b.jpg", b"x", "image/jpeg"))]
    r = await harness.client.post(f"/trips/{tid}/photos", headers=key, files=files)
    assert r.status_code == 507 and "full" in r.json()["detail"]


async def test_my_trips_dashboard_cards(harness):
    tid, key = await plan(harness)
    other = (await harness.client.post("/rooms", json={"name": "Ana"})).json()
    body = {
        "trips": [
            {"trip_id": tid, "key": key["X-Trip-Key"]},
            {"trip_id": other["trip_id"], "key": other["key"]},
            {"trip_id": tid, "key": "not-the-key"},  # a forgotten or revoked key
            {"trip_id": "nope", "key": "x"},
        ]
    }
    r = (await harness.client.post("/me/trips", json=body)).json()
    cards = {c["trip_id"]: c for c in r["trips"]}
    assert set(cards) == {tid, other["trip_id"]} and r["unknown"] == ["nope"]
    planned = cards[tid]
    assert planned["destinations"] and planned["start"] and planned["currency"] and planned["total_pp"] > 0
    assert planned["room"] is False and planned["you"]["role"] == "organiser"
    assert (
        cards[other["trip_id"]]["room"] is True
        and cards[other["trip_id"]]["code"]
        and cards[other["trip_id"]]["destinations"] == []
    )
    too_many = {"trips": [{"trip_id": tid, "key": "k"}] * 51}
    assert (await harness.client.post("/me/trips", json=too_many)).status_code == 422

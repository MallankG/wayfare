import json
import shutil
from datetime import date, timedelta

from agents.schemas import Itinerary

from api.feed import DATA, shifted, start_for, sync_templates

SLUG = "lisbon-porto-5-days-rail"


def template() -> Itinerary:
    return Itinerary.model_validate(json.loads((DATA / f"{SLUG}.json").read_text())["itinerary"])


def test_shift_moves_every_date_and_keeps_times():
    it = template()
    start = start_for(it.brief.start, date(2027, 3, 1))
    assert start.weekday() == it.brief.start.weekday() and start >= date(2027, 3, 22)  # 3 weeks out, same weekday
    out = shifted(it, start)
    delta = start - it.brief.start
    assert out.brief.start == start and out.brief.end == it.brief.end + delta
    assert [d.date for d in out.days] == [d.date + delta for d in it.days]
    assert [s.check_in for s in out.stays] == [s.check_in + delta for s in it.stays]
    assert [leg.depart for leg in out.legs] == [leg.depart + delta for leg in it.legs]
    slot_legs = [(s.leg_in.depart, s.start) for d in out.days for s in d.slots if s.leg_in]
    assert slot_legs and all(dep.date() in {d.date for d in out.days} for dep, _ in slot_legs)
    assert [s.start for d in out.days for s in d.slots] == [s.start for d in it.days for s in d.slots]  # times stay
    assert out.context and [w.date for w in out.context.windows] == [d.date for d in out.days]
    assert all(d.weather is None for d in out.days)  # forecasts were for other dates
    assert it.brief.start != start  # the template itself is untouched


def test_off_weekday_start_is_rechecked():
    it = template()
    out = shifted(it, it.brief.start + timedelta(days=3))  # weekday changes: opening hours re-checked
    assert out.validation is not it.validation and out.days[0].date.weekday() != it.days[0].date.weekday()


async def test_feed_sync_list_detail_and_use(harness, tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    shutil.copy(DATA / f"{SLUG}.json", folder)
    sessions = harness.deps["sessions"]
    assert await sync_templates(sessions, folder) == 1
    assert await sync_templates(sessions, folder) == 0  # unchanged files aren't re-read

    r = await harness.client.get("/feed")
    assert r.status_code == 200 and "public" in r.headers["cache-control"]
    [card] = r.json()["templates"]
    assert card["slug"] == SLUG and card["days"] == 5 and "itinerary" not in card and "data" not in card
    assert "rail" in r.json()["tags"]
    assert (await harness.client.get("/feed", params={"q": "porto cellars"})).json()["templates"]
    assert not (await harness.client.get("/feed", params={"q": "tokyo"})).json()["templates"]
    assert not (await harness.client.get("/feed", params={"tag": "beach"})).json()["templates"]

    detail = (await harness.client.get(f"/feed/{SLUG}")).json()
    assert detail["itinerary"]["days"] and "context" not in detail["itinerary"]  # viewing doesn't need it
    assert (await harness.client.get("/feed/nope")).status_code == 404

    start = (date.today() + timedelta(days=30)).isoformat()
    r = await harness.client.post(f"/feed/{SLUG}/use", json={"name": "Sam", "start": start})
    assert r.status_code == 201
    tid, key = r.json()["trip_id"], {"X-Trip-Key": r.json()["key"]}
    trip = (await harness.client.get(f"/trips/{tid}", headers=key)).json()
    assert trip["itinerary"]["data"]["brief"]["start"] == start and trip["itinerary"]["version"] == 1
    assert trip["itinerary"]["data"]["context"]  # the copy keeps what canvas edits and refinements need
    assert "Change anything" in trip["messages"][-1]["text"]

    room = (await harness.client.post(f"/feed/{SLUG}/use", json={"name": "Ana", "room": True})).json()
    assert room["code"]  # plan it with friends: a room with a join code
    from api.db import Template

    async with sessions() as s:
        assert (await s.get(Template, SLUG)).uses == 2  # counted once each trip exists

    # the copy is yours: a canvas edit makes version 2 and leaves the template alone
    slot = trip["itinerary"]["data"]["days"][0]["slots"][0]["id"]
    op = {"type": "lock_slot", "slot_id": slot, "locked": True}
    r = await harness.client.patch(f"/trips/{tid}/itinerary", json={"base_version": 1, "op": op}, headers=key)
    assert r.status_code == 200 and r.json()["version"] == 2
    again = (await harness.client.get(f"/feed/{SLUG}")).json()
    assert again["itinerary"]["days"][0]["slots"][0]["locked"] is False

    bad = await harness.client.post(f"/feed/{SLUG}/use", json={"start": "2001-01-01"})
    assert bad.status_code == 422

    folder.joinpath(f"{SLUG}.json").unlink()  # a template removed from git leaves the feed
    assert await sync_templates(sessions, folder) == 1
    assert (await harness.client.get(f"/feed/{SLUG}")).status_code == 404

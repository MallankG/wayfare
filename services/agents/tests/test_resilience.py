"""Fixes from the M1 review: overnight arrivals, Overpass error replies, provider outages, short windows."""

from datetime import datetime, time, timedelta

import httpx
import pytest

from agents.nodes import clean_draft, day_windows
from agents.scheduler import DayWindow
from agents.schemas import CityStop, DayDraft, DayPlanDraft, Leg, PlannedStop, RouteSkeleton
from agents.tools import Tools
from agents.tools import http as http_mod
from agents.tools.http import Cache, Http
from agents.tools.osm import _overpass
from tests.fakes import SIGHTS, lisbon_brief


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(http_mod, "wait_exponential", lambda **_: lambda _state: 0)


def test_overnight_arrival_blanks_the_days_before_landing():
    brief = lisbon_brief()
    sk = RouteSkeleton(stops=[CityStop(city="Lisbon, Portugal", nights=brief.nights)])
    flight = Leg(
        mode="flight",
        from_name="Tokyo, Japan",
        to_name="Lisbon, Portugal",
        depart=datetime.combine(brief.start, time(19)),
        arrive=datetime.combine(brief.start + timedelta(days=1), time(15)),
    )
    w = day_windows(brief, sk, [flight])
    assert w[0].hours == 0
    assert w[1].earliest == datetime.combine(brief.start + timedelta(days=1), time(16, 30))


def test_short_windows_get_no_stops():
    day = lisbon_brief().start
    w = DayWindow(0, day, "Lisbon, Portugal", datetime.combine(day, time(20)), datetime.combine(day, time(21, 30)))
    stop = PlannedStop(
        place_id=SIGHTS[0].place_id, kind="activity", duration_min=60, est_cost=0, description="", tips=[]
    )
    draft = DayPlanDraft(days=[DayDraft(day_index=0, theme="", stops=[stop])])
    assert clean_draft(draft, [w], {"Lisbon, Portugal": SIGHTS}).days[0].stops == []


async def test_overpass_error_reply_falls_back_and_is_not_cached(tmp_path):
    hits: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        hits.append(req.url.host)
        if req.url.host == "busy.example":
            return httpx.Response(200, json={"elements": [], "remark": "runtime error: Query timed out"})
        return httpx.Response(200, json={"elements": [{"type": "node", "id": 1}]})

    http = Http("test", Cache(tmp_path / "c.sqlite"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    urls = "https://busy.example/api,https://ok.example/api"
    assert await _overpass(http, urls, "q") == [{"type": "node", "id": 1}]
    assert await _overpass(http, urls, "q") == [{"type": "node", "id": 1}]
    assert hits == ["busy.example", "ok.example", "busy.example"]  # the bad reply was never cached


async def test_provider_outages_degrade_instead_of_crashing(tmp_path):
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    tools = Tools(http=Http("test", Cache(tmp_path / "c.sqlite"), client))
    a, b = (38.70, -9.14), (38.72, -9.13)
    assert await tools.route(a, b, "pedestrian") is None
    assert await tools.transit(a, b, datetime(2027, 3, 10, 9), 0) is None
    assert await tools.forecast(a, []) == (0, {})


async def test_stops_that_dont_fit_are_reported_not_wrapped():
    from agents.legs import LegContext
    from agents.scheduler import schedule_day
    from agents.schemas import Stay
    from tests.fakes import FakeTools

    day = lisbon_brief().start
    w = DayWindow(0, day, "Lisbon, Portugal", datetime.combine(day, time(9)), datetime.combine(day, time(12)))
    stay = Stay(city=w.city, name="Hotel", lat=38.71, lng=-9.14, check_in=day, check_out=day, nightly=0)
    stops = [
        PlannedStop(place_id=p.place_id, kind="activity", duration_min=90, est_cost=0, description="", tips=[])
        for p in SIGHTS[2:6]
    ]
    out = await schedule_day(
        FakeTools(),
        w,
        DayDraft(day_index=0, theme="", stops=stops),
        {p.place_id: p for p in SIGHTS},
        stay,
        LegContext("mid", "balanced"),
        set(),
        "balanced",
        None,
    )
    assert out.unscheduled and all(s.start < time(12) for s in out.slots)


def test_osm_tags_give_a_popularity_prior():
    from agents.tools.osm import _osm_popularity

    famous = {"tourism": "museum", "wikidata": "Q1", "wikipedia": "pt:X", "heritage": "2", "name:en": "X"}
    assert _osm_popularity(famous) > _osm_popularity({"tourism": "museum"}) > 0
    assert _osm_popularity(famous) <= 0.6

"""Deterministic pieces: polyline codec, leg chooser, skeleton repair, opening hours, validator."""

from datetime import date, datetime, time, timedelta

from agents.legs import LegContext, Option, choose
from agents.nodes import fix_skeleton
from agents.scheduler import DayWindow, _opening_wait, is_open
from agents.schemas import CityStop, Day, Itinerary, PlaceRef, RouteSkeleton, Slot, ValidationReport
from agents.tools.geo import decode_polyline, encode_polyline
from agents.tools.routing import timetable_date
from agents.validator import validate
from tests.fakes import lisbon_brief

NOON = datetime(2027, 3, 10, 12, 0)


def test_polyline_roundtrip():
    pts = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert encode_polyline(pts, 5) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"  # Google's reference example
    assert decode_polyline(encode_polyline(pts)) == pts


def ctx(comfort="mid", **kw) -> LegContext:
    return LegContext(comfort=comfort, pace="balanced", **kw)


def test_short_hops_always_walk():
    walk = Option("walk", 9, 0.0, 700)
    taxi = Option("taxi", 3, 6.0, 900)
    assert choose([walk, taxi], NOON, ctx("luxury"))[0].mode == "walk"


def test_budget_prefers_transit_luxury_prefers_taxi():
    opts = [
        Option("walk", 50, 0.0, 4000),
        Option("transit", 22, 2.0, 4500, transfers=1),
        Option("taxi", 12, 14.0, 4200),
    ]
    assert choose(opts, NOON, ctx("budget"))[0].mode == "transit"
    best, why = choose(opts, NOON, ctx("luxury"))
    assert best.mode == "taxi" and "10 min faster than transit for 12.00 USD more" in why
    best, why = choose(opts, NOON, ctx("mid"))
    assert best.mode == "transit" and "taxi saves 10 min for 12.00 USD more" in why


def test_rain_and_night_push_off_long_walks():
    opts = [Option("walk", 22, 0.0, 1800), Option("transit", 16, 2.0, 2000)]
    assert choose(opts, NOON, ctx("budget"))[0].mode == "walk"
    assert choose(opts, NOON, ctx("budget", rainy=True))[0].mode == "transit"


def test_budget_cap_is_hard():
    opts = [Option("walk", 40, 0.0, 3200), Option("taxi", 10, 20.0, 3500)]
    assert choose(opts, NOON, ctx("luxury", budget_left=5.0))[0].mode == "walk"


def test_fix_skeleton_repairs_llm_output():
    sk = RouteSkeleton(stops=[CityStop(city="Porto, Portugal", nights=5), CityStop(city="Madrid, Spain", nights=2)])
    fixed = fix_skeleton(sk, ["Lisbon, Portugal", "Porto, Portugal"], 4)
    assert [s.city for s in fixed.stops] == ["Porto, Portugal", "Lisbon, Portugal"]
    assert sum(s.nights for s in fixed.stops) == 4 and min(s.nights for s in fixed.stops) >= 1


def test_opening_hours_wait_and_check():
    tue_9 = datetime(2026, 12, 1, 9, 0)  # a Tuesday
    assert _opening_wait("Tu-Su 09:30-18:00", tue_9) == tue_9.replace(minute=30)
    assert _opening_wait("Tu-Su 14:00-18:00", tue_9) == tue_9  # too long to wait
    assert is_open("Tu-Su 09:30-18:00", datetime(2026, 11, 30, 11, 0)) is False  # Monday
    assert is_open("not a real schedule ???", tue_9) is None


def test_timetable_date_keeps_weekday():
    today = date(2026, 11, 21)
    far = date(2027, 3, 10)
    probe = timetable_date(far, today)
    assert probe.weekday() == far.weekday() and probe <= today + timedelta(days=14)
    assert timetable_date(today + timedelta(days=3), today) == today + timedelta(days=3)


def _slot(i: int, start: time, end: time, place: PlaceRef | None = None, kind="activity", cost=10.0) -> Slot:
    return Slot(id=f"d0-s{i}", start=start, end=end, kind=kind, place=place, cost=cost)


def test_validator_catches_rule_breaks():
    brief = lisbon_brief(pace="relaxed", budget_pp=100, must_visit=["Belém Tower"])
    day = date(2026, 12, 1)  # Tuesday
    museum = PlaceRef(
        place_id="osm:node/4", name="Museum", category="museum", lat=0, lng=0, opening_hours="We-Mo 10:00-18:00"
    )
    slots = [
        _slot(0, time(9), time(10)),
        _slot(1, time(9, 30), time(11)),
        _slot(2, time(12), time(13), museum),
        _slot(3, time(14), time(15)),
        _slot(4, time(16), time(17)),
    ]
    it = Itinerary(
        brief=brief,
        legs=[],
        stays=[],
        days=[Day(date=day, city="Lisbon, Portugal", slots=slots)],
        total_pp=150,
        cost_breakdown={"transport": 0, "lodging": 50},
        validation=ValidationReport(),
    )
    window = DayWindow(0, day, "Lisbon, Portugal", datetime.combine(day, time(9)), datetime.combine(day, time(22)))
    codes = {i.code for i in validate(it, [window], {"Belém Tower": "osm:node/1", "Nowhere Café": None}).issues}
    assert {
        "overlap",
        "closed",
        "too_many",
        "must_visit_missing",
        "must_visit_unresolved",
        "over_budget",
        "meals",
    } <= codes

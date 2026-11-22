"""Routing: Valhalla (walk / drive) and Transitous (public transport, MOTIS 2 API)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

from agents.schemas import LegStep
from agents.tools.geo import LatLng, decode_polyline, encode_polyline, haversine_m
from agents.tools.http import Http

WEEK = 7 * 86_400


@dataclass(frozen=True)
class RouteResult:
    duration_s: int
    distance_m: int
    polyline: str  # precision 6


@dataclass(frozen=True)
class TransitResult:
    depart: datetime  # trip-local, naive
    arrive: datetime
    transfers: int
    distance_m: int
    polyline: str
    steps: list[LegStep]

    @property
    def modes(self) -> set[str]:
        return {s.mode for s in self.steps if s.mode != "WALK"}


async def valhalla_route(http: Http, base: str, a: LatLng, b: LatLng, costing: str) -> RouteResult | None:
    body = {
        "locations": [{"lat": a[0], "lon": a[1]}, {"lat": b[0], "lon": b[1]}],
        "costing": costing,
        "units": "kilometers",
        "directions_type": "none",
    }
    try:
        data = await http.request("POST", f"{base}/route", json_body=body, ttl=WEEK)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 400:  # no route between the points
            return None
        raise
    trip = data["trip"]
    return RouteResult(
        round(trip["summary"]["time"]), round(trip["summary"]["length"] * 1000), trip["legs"][0]["shape"]
    )


def timetable_date(d: date, today: date | None = None) -> date:
    """Transit feeds only cover the next weeks. For later trips, query the same weekday next week."""
    today = today or date.today()
    if d <= today + timedelta(days=45):
        return d
    probe = today + timedelta(days=7)
    return probe + timedelta(days=(d.weekday() - probe.weekday()) % 7)


def _local(iso: str, offset_s: int) -> datetime:
    return (datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(UTC) + timedelta(seconds=offset_s)).replace(
        tzinfo=None
    )


async def transitous_plan(
    http: Http,
    base: str,
    a: LatLng,
    b: LatLng,
    depart: datetime,
    utc_offset_s: int,
    modes: str = "TRANSIT",
) -> TransitResult | None:
    """Earliest-arriving public transport itinerary. `depart` is trip-local; the result is mapped back."""
    query_day = timetable_date(depart.date())
    shift = datetime.combine(query_day, depart.time()) - depart
    t_utc = (depart + shift - timedelta(seconds=utc_offset_s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        data = await http.request(
            "GET",
            f"{base}/api/v6/plan",
            params={
                "fromPlace": f"{a[0]},{a[1]}",
                "toPlace": f"{b[0]},{b[1]}",
                "time": t_utc,
                "transitModes": modes,
                "numItineraries": 3,
            },
            ttl=86_400,
        )
    except httpx.HTTPStatusError as e:
        if 400 <= e.response.status_code < 500:
            return None
        raise
    its = [it for it in data.get("itineraries", []) if any(leg["mode"] != "WALK" for leg in it["legs"])]
    if not its:
        return None
    it = min(its, key=lambda i: i["endTime"])
    points: list[LatLng] = []
    steps: list[LegStep] = []
    distance = 0.0
    for leg in it["legs"]:
        geom = leg.get("legGeometry") or {}
        pts = decode_polyline(geom["points"], geom.get("precision", 6)) if geom.get("points") else []
        points.extend(pts)
        distance += leg.get("distance") or sum(haversine_m(p, q) for p, q in zip(pts, pts[1:], strict=False))
        color = leg.get("routeColor")
        steps.append(
            LegStep(
                mode=leg["mode"],
                line=leg.get("routeShortName") or leg.get("displayName") or leg.get("routeLongName"),
                color=f"#{color}" if color else None,
                from_name=leg["from"].get("name", ""),
                to_name=leg["to"].get("name", ""),
                depart=_local(leg["startTime"], utc_offset_s) - shift,
                duration_min=round(leg.get("duration", 0) / 60),
            )
        )
    return TransitResult(
        depart=_local(it["startTime"], utc_offset_s) - shift,
        arrive=_local(it["endTime"], utc_offset_s) - shift,
        transfers=it.get("transfers", 0),
        distance_m=round(distance),
        polyline=encode_polyline(points),
        steps=steps,
    )

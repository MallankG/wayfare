"""Leg mode optimiser (PRD §5.5): walk vs public transport vs taxi, scored on time and money."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol

from agents import estimates
from agents.schemas import Comfort, Leg, LegStep, Pace
from agents.tools.geo import LatLng, haversine_m

VALUE_OF_TIME_USD_PER_MIN: dict[str, float] = {"budget": 0.06, "mid": 0.25, "luxury": 1.5}
TRANSIT_HASSLE_USD: dict[str, float] = {"budget": 0.5, "mid": 1.0, "luxury": 4.0}  # crowds, stairs, finding the stop
WALK_CAP_MIN: dict[str, int] = {"relaxed": 15, "balanced": 25, "packed": 35}
ALWAYS_WALK_M = 800


class Point(Protocol):
    name: str
    lat: float
    lng: float


@dataclass
class LegContext:
    comfort: Comfort
    pace: Pace
    travellers: int = 1
    mobility_limited: bool = False
    rainy: bool = False
    usd_rate: float = 1.0  # 1 USD in the trip currency
    currency: str = "USD"
    country_code: str = ""
    utc_offset_s: int = 0
    budget_left: float | None = None  # today's local-transport budget per person, trip currency


@dataclass
class Option:
    mode: Literal["walk", "transit", "taxi"]
    minutes: int
    cost: float  # per person, trip currency
    distance_m: int
    polyline: str | None = None
    steps: list[LegStep] = field(default_factory=list)
    transfers: int = 0
    estimated_cost: bool = True


def walk_cap(ctx: LegContext) -> int:
    return 10 if ctx.mobility_limited else WALK_CAP_MIN[ctx.pace]


def score(opt: Option, depart: datetime, ctx: LegContext) -> float:
    """Lower is better. Units: USD-equivalent."""
    s = opt.minutes * VALUE_OF_TIME_USD_PER_MIN[ctx.comfort] + opt.cost / ctx.usd_rate
    if opt.mode == "walk":
        s += max(0, opt.minutes - walk_cap(ctx)) * 1.5
        if ctx.rainy and opt.minutes > 10:
            s += 4
        if depart.hour >= 21 and opt.minutes > 15:
            s += 4
    elif opt.mode == "transit":
        s += TRANSIT_HASSLE_USD[ctx.comfort] + 3 * max(0, opt.transfers - 2)
    if ctx.budget_left is not None and opt.cost > ctx.budget_left + 1e-9:
        s += 1e6
    return s


def _money(x: float, ctx: LegContext) -> str:
    return "free" if x < 0.005 else f"{x:.2f} {ctx.currency}"


def choose(options: list[Option], depart: datetime, ctx: LegContext) -> tuple[Option, str]:
    walk = next((o for o in options if o.mode == "walk"), None)
    if walk and walk.distance_m < ALWAYS_WALK_M and walk.minutes <= walk_cap(ctx):
        return walk, f"walk: {walk.minutes} min, under {ALWAYS_WALK_M} m"
    ranked = sorted(options, key=lambda o: score(o, depart, ctx))
    best = ranked[0]
    why = f"{best.mode}: {best.minutes} min, {_money(best.cost, ctx)}"
    if len(ranked) > 1:
        alt = ranked[1]
        dt, dc = alt.minutes - best.minutes, alt.cost - best.cost
        if dt < 0:  # the runner-up is faster
            why += f"; {alt.mode} saves {-dt} min for {_money(dc, ctx)} more" if dc > 0 else ""
        elif dc < 0:  # the runner-up is cheaper but slower
            why += f"; {dt} min faster than {alt.mode} for {_money(-dc, ctx)} more"
        elif dc > 0:
            why += f"; saves {_money(dc, ctx)} vs {alt.mode}"
    return best, why


async def build_leg(tools, a: Point, b: Point, depart: datetime, ctx: LegContext) -> Leg:  # tools: agents.tools.Tools
    pa: LatLng = (a.lat, a.lng)
    pb: LatLng = (b.lat, b.lng)
    options: list[Option] = []
    walk = await tools.route(pa, pb, "pedestrian")
    if walk:
        options.append(
            Option(
                "walk",
                max(1, round(walk.duration_s / 60)),
                0.0,
                walk.distance_m,
                walk.polyline,
                estimated_cost=False,
            )
        )
    else:  # no route found: straight line × 1.3 at 4.5 km/h, still better than failing the day
        d = haversine_m(pa, pb) * 1.3
        options.append(Option("walk", max(1, round(d / 75)), 0.0, round(d)))
    distance = options[0].distance_m
    if distance >= ALWAYS_WALK_M or options[0].minutes > walk_cap(ctx):
        drive = await tools.route(pa, pb, "auto")
        if drive:
            minutes = max(1, round(drive.duration_s / 60) + 4)  # + pickup wait
            fare = estimates.taxi_usd(drive.distance_m / 1000, minutes, ctx.country_code) * ctx.usd_rate
            options.append(
                Option(
                    "taxi",
                    minutes,
                    round(fare / min(max(ctx.travellers, 1), 4), 2),
                    drive.distance_m,
                    drive.polyline,
                )
            )
        transit = await tools.transit(pa, pb, depart, ctx.utc_offset_s)
        if transit and transit.modes:
            rides = sum(1 for s in transit.steps if s.mode != "WALK")
            fare = round(rides * estimates.TRANSIT_FARE_USD * estimates.index(ctx.country_code) * ctx.usd_rate, 2)
            minutes = max(1, round((transit.arrive - depart).total_seconds() / 60))  # includes waiting
            options.append(
                Option(
                    "transit",
                    minutes,
                    fare,
                    transit.distance_m,
                    transit.polyline,
                    transit.steps,
                    transit.transfers,
                )
            )
    best, why = choose(options, depart, ctx)
    if ctx.budget_left is not None:
        ctx.budget_left -= best.cost
    return Leg(
        mode=best.mode,
        from_name=a.name,
        to_name=b.name,
        depart=depart,
        arrive=depart + timedelta(minutes=best.minutes),
        distance_m=best.distance_m,
        cost=best.cost,
        cost_is_estimate=best.estimated_cost,
        polyline=best.polyline,
        steps=best.steps,
        provider={"walk": "Valhalla", "taxi": "Valhalla (fare estimate)", "transit": "Transitous"}[best.mode],
        why=why,
    )

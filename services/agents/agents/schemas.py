"""Typed hand-offs between agents (PRD §6.2).

All money is a plain float in the trip currency (`TripBrief.currency`); tools convert at the
boundary. Times are trip-local and naive.
"""

from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel, Field

Comfort = Literal["budget", "mid", "luxury"]
Pace = Literal["relaxed", "balanced", "packed"]
LegMode = Literal["walk", "transit", "taxi", "train", "bus", "flight", "ferry"]
NodeName = Literal["route_plan", "transport", "lodging", "day_plan", "schedule"]


class TripBrief(BaseModel):
    """What one itinerary variant must satisfy. Produced by the Concierge from the user's words."""

    label: str = "Main"
    destinations: list[str] = Field(description='Cities in visiting order, each as "City, Country"')
    origin: str | None = Field(None, description='Home city as "City, Country", if known')
    start: date = Field(description="Arrival day at the first destination")
    end: date = Field(description="Departure day from the last destination")
    travellers: int = 1
    currency: str = Field("USD", description="ISO 4217 code the user thinks in")
    budget_pp: float | None = Field(None, description="Hard cap per person for the whole trip")
    comfort: Comfort = "mid"
    pace: Pace = "balanced"
    interests: list[str] = []
    dietary: list[str] = []
    must_visit: list[str] = Field([], description="Place or restaurant names the user insists on")
    avoid: list[str] = []
    mobility_limited: bool = False
    notes: str = ""

    @property
    def nights(self) -> int:
        return max((self.end - self.start).days, 0)


class PlaceRef(BaseModel):
    place_id: str  # "osm:node/123"
    name: str
    category: str  # attraction, museum, viewpoint, restaurant, cafe, bar, park, hotel …
    lat: float
    lng: float
    city: str = ""
    wikidata: str | None = None
    popularity: float = 0.0  # 0–1, from Wikidata sitelinks
    opening_hours: str | None = None  # raw OSM opening_hours syntax
    website: str | None = None
    photo_url: str | None = None
    tags: dict[str, str] = {}  # selected OSM tags: cuisine, diet:*, fee, wheelchair

    @property
    def osm_url(self) -> str:
        return "https://www.openstreetmap.org/" + self.place_id.removeprefix("osm:")


class LegStep(BaseModel):
    mode: str  # WALK, BUS, SUBWAY, RAIL … (MOTIS modes) or walk/taxi
    line: str | None = None
    color: str | None = None
    from_name: str = ""
    to_name: str = ""
    depart: datetime | None = None
    duration_min: int = 0


class Leg(BaseModel):
    mode: LegMode
    from_name: str
    to_name: str
    depart: datetime
    arrive: datetime
    distance_m: int | None = None
    cost: float | None = None
    cost_is_estimate: bool = True
    polyline: str | None = None  # Google polyline encoding, precision 6
    steps: list[LegStep] = []
    provider: str | None = None
    deep_link: str | None = None
    why: str = ""

    @property
    def duration_min(self) -> int:
        return round((self.arrive - self.depart).total_seconds() / 60)


class Slot(BaseModel):
    id: str
    start: time
    end: time
    kind: Literal["activity", "meal", "lodging", "free"]
    place: PlaceRef | None = None
    cost: float | None = None
    cost_is_estimate: bool = True
    source: Literal["must_visit", "suggested", "user_edit", "system"] = "suggested"
    description: str = ""
    tips: list[str] = []
    booking: str | None = None
    leg_in: Leg | None = None
    locked: bool = False
    notes: str | None = None
    warnings: list[str] = []


class Weather(BaseModel):
    summary: str
    t_max: float | None = None
    t_min: float | None = None
    rain_prob: int | None = None

    @property
    def rainy(self) -> bool:
        return (self.rain_prob or 0) >= 60


class Day(BaseModel):
    date: date
    city: str
    theme: str = ""
    slots: list[Slot] = []
    leg_home: Leg | None = None
    unscheduled: list[str] = []  # planned stops that did not fit the day's window
    weather: Weather | None = None
    subtotal: float = 0.0


class Stay(BaseModel):
    city: str
    name: str
    lat: float
    lng: float
    check_in: date
    check_out: date
    nightly: float  # per room
    rooms: int = 1
    stars: float | None = None
    rating: float | None = None
    cost_is_estimate: bool = True
    provider: str | None = None
    deep_link: str | None = None
    photo_url: str | None = None

    @property
    def total(self) -> float:
        return self.nightly * self.rooms * max((self.check_out - self.check_in).days, 0)


class CityStop(BaseModel):
    city: str = Field(description='Exactly as written in the brief, "City, Country"')
    nights: int


class RouteSkeleton(BaseModel):
    stops: list[CityStop]
    rationale: str = ""


class ValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    message: str
    owner: NodeName
    day_index: int | None = None
    slot_id: str | None = None


class ValidationReport(BaseModel):
    issues: list[ValidationIssue] = []

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)


class Itinerary(BaseModel):
    brief: TripBrief
    legs: list[Leg]  # long-distance: flights, trains, coaches between cities
    stays: list[Stay]
    days: list[Day]
    total_pp: float
    cost_breakdown: dict[str, float]  # per person: transport, lodging, activities, meals, local_transport
    validation: ValidationReport
    attributions: list[str] = []


# ---- LLM output schemas (kept flat and fully required: easier for open models) ----


class PlannedStop(BaseModel):
    place_id: str = Field(description="Must be an id from the candidate list")
    kind: Literal["activity", "meal"]
    duration_min: int = Field(description="Time spent at the place")
    est_cost: float = Field(description="Estimated cost per person in the trip currency (0 if free)")
    description: str = Field(description="1–2 lines: what it is and why it fits this group")
    tips: list[str] = Field(description="0–2 practical tips (tickets, queues, dress code)")


class DayDraft(BaseModel):
    day_index: int
    theme: str
    stops: list[PlannedStop] = Field(description="In visiting order, meals included")


class DayPlanDraft(BaseModel):
    days: list[DayDraft]

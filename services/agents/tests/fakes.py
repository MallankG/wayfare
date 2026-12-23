"""Offline stand-ins for the LLM and the map/travel services."""

import inspect
from collections.abc import Callable
from datetime import date, datetime, timedelta

from pydantic import BaseModel

from agents.schemas import Comfort, Leg, PlaceRef, Stay, Weather
from agents.tools import City, RouteResult, Tools, TransitResult
from agents.tools.geo import LatLng, encode_polyline, haversine_m

LISBON = City("Lisbon, Portugal", 38.7077, -9.1366, "PT")


def place(i: int, name: str, category: str, lat: float, lng: float, hours: str | None = None) -> PlaceRef:
    return PlaceRef(
        place_id=f"osm:node/{i}",
        name=name,
        category=category,
        lat=lat,
        lng=lng,
        city=LISBON.name,
        popularity=1 - i / 100,
        opening_hours=hours,
    )


SIGHTS = [
    place(1, "Belém Tower", "attraction", 38.6916, -9.2160, "Tu-Su 09:30-18:00"),
    place(2, "Jerónimos Monastery", "attraction", 38.6979, -9.2068, "Tu-Su 09:30-18:00"),
    place(3, "São Jorge Castle", "castle", 38.7139, -9.1334),
    place(4, "Gulbenkian Museum", "museum", 38.7372, -9.1546, "We-Mo 10:00-18:00"),
    place(5, "Miradouro da Senhora do Monte", "viewpoint", 38.7190, -9.1325),
    place(6, "Alfama", "attraction", 38.7114, -9.1300),
    place(7, "LX Factory", "attraction", 38.7037, -9.1784),
    place(8, "Oceanário", "aquarium", 38.7635, -9.0937, "10:00-19:00"),
]
FOOD = [
    place(50, "Time Out Market", "restaurant", 38.7069, -9.1460, "10:00-24:00"),
    place(51, "Cervejaria Ramiro", "restaurant", 38.7206, -9.1355, "Tu-Su 12:00-24:00"),
    place(52, "Ao 26 Vegan Food Project", "restaurant", 38.7097, -9.1421),
    place(53, "Pastéis de Belém", "cafe", 38.6975, -9.2032, "08:00-23:00"),
]


class FakeTools(Tools):
    def __init__(self) -> None:  # no HTTP client, no cache
        self.calls: list[str] = []

    async def geocode_city(self, query: str) -> City | None:
        return City(query, LISBON.lat, LISBON.lng, "PT") if "lisbon" in query.lower() else None

    async def attractions(self, city: City) -> list[PlaceRef]:
        return [p.model_copy() for p in SIGHTS]

    async def restaurants(self, center, city, dietary, interests) -> list[PlaceRef]:
        return [p.model_copy() for p in FOOD]

    async def find_place(self, name: str, city: City) -> PlaceRef | None:
        return None

    async def search_places(self, query: str, city: City) -> list[PlaceRef]:
        return [p for p in SIGHTS + FOOD if query.lower() in p.name.lower()]

    async def route(self, a: LatLng, b: LatLng, costing: str) -> RouteResult | None:
        d = haversine_m(a, b) * 1.3
        speed = 1.3 if costing == "pedestrian" else 7.0  # m/s
        return RouteResult(round(d / speed), round(d), encode_polyline([a, b]))

    async def transit(
        self, a: LatLng, b: LatLng, depart: datetime, utc_offset_s: int, modes: str = "TRANSIT"
    ) -> TransitResult | None:
        self.calls.append("transit")
        return None

    async def forecast(self, at: LatLng, days: list[date]) -> tuple[int, dict[date, Weather]]:
        return 0, {}

    async def fx(self, src: str, dst: str) -> float:
        return 1.0 if src == dst else 0.9

    async def flight(
        self, origin: City, dest: City, day: date, travellers: int, comfort: Comfort, currency: str
    ) -> Leg | None:
        return None

    async def hotel(self, city, center, check_in, check_out, travellers, comfort, currency) -> Stay | None:
        return None

    async def aclose(self) -> None:
        pass


class FakeLLM:
    """Answers each schema with a handler; records prompts so tests can assert on them."""

    def __init__(self, handlers: dict[type, Callable[[str], BaseModel]]) -> None:
        self.handlers = handlers
        self.prompts: list[tuple[str, str]] = []

    async def structured(self, size, schema, system, user):
        self.prompts.append((schema.__name__, user))
        out = self.handlers[schema](user)
        return await out if inspect.isawaitable(out) else out


def lisbon_brief(**kw):
    from agents.schemas import TripBrief

    start = date.today() + timedelta(days=40)
    start += timedelta(days=(1 - start.weekday()) % 7)  # Tuesday: fake sights close on Mondays
    return TripBrief(
        destinations=["Lisbon, Portugal"], start=start, end=start + timedelta(days=3), currency="EUR", **kw
    )

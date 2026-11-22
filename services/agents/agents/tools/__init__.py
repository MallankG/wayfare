"""The tool belt agents use. Nodes only talk to `Tools`, so tests swap in a fake subclass."""

import logging
from datetime import date, datetime

from agents.config import Settings
from agents.schemas import Comfort, Leg, PlaceRef, Stay, Weather
from agents.tools import booking, meteo, osm, routing
from agents.tools.geo import LatLng
from agents.tools.http import Cache, Http, Store
from agents.tools.osm import City
from agents.tools.routing import RouteResult, TransitResult

log = logging.getLogger(__name__)

__all__ = ["City", "RouteResult", "TransitResult", "Tools"]


class Tools:
    def __init__(self, settings: Settings | None = None, http: Http | None = None, store: Store | None = None) -> None:
        """`store`: where the response cache persists (default: a local SQLite file)."""
        self.s = settings or Settings()
        self.http = http or Http(self.s.user_agent, Cache(store or self.s.cache_path))

    async def geocode_city(self, query: str) -> City | None:
        return await osm.geocode_city(self.http, self.s.photon_url, query)

    async def attractions(self, city: City) -> list[PlaceRef]:
        return await osm.attractions(self.http, self.s.overpass_url, city)

    async def restaurants(self, center: LatLng, city: str, dietary: list[str], interests: list[str]) -> list[PlaceRef]:
        return await osm.restaurants(self.http, self.s.overpass_url, center, city, dietary, interests)

    async def find_place(self, name: str, city: City) -> PlaceRef | None:
        return await osm.find_place(self.http, self.s.photon_url, self.s.overpass_url, name, city)

    async def search_places(self, query: str, city: City) -> list[PlaceRef]:
        return await osm.search(self.http, self.s.photon_url, query, city)

    async def route(self, a: LatLng, b: LatLng, costing: str) -> RouteResult | None:
        try:
            return await routing.valhalla_route(self.http, self.s.valhalla_url, a, b, costing)
        except Exception:  # routing outage: callers fall back to straight-line estimates
            log.exception("valhalla route failed")
            return None

    async def transit(
        self, a: LatLng, b: LatLng, depart: datetime, utc_offset_s: int, modes: str = "TRANSIT"
    ) -> TransitResult | None:
        try:
            return await routing.transitous_plan(self.http, self.s.transitous_url, a, b, depart, utc_offset_s, modes)
        except Exception:  # transit outage: walk / taxi / estimated coach still work
            log.exception("transitous plan failed")
            return None

    async def forecast(self, at: LatLng, days: list[date]) -> tuple[int, dict[date, Weather]]:
        try:
            return await meteo.forecast(self.http, at[0], at[1], days)
        except Exception:  # weather is optional; UTC offset 0 only skews transit lookups
            log.exception("open-meteo forecast failed")
            return 0, {}

    async def fx(self, src: str, dst: str) -> float:
        return await meteo.fx_rate(self.http, src, dst)

    async def flight(
        self, origin: City, dest: City, day: date, travellers: int, comfort: Comfort, currency: str
    ) -> Leg | None:
        if not self.s.duffel_api_key:
            return None
        try:
            found = await booking.duffel_flight(
                self.http, self.s.duffel_api_key, origin, dest, day, travellers, comfort
            )
        except Exception:  # a provider outage degrades to an estimate, never fails the plan
            log.exception("duffel lookup failed")
            return None
        if not found:
            return None
        leg, cur = found
        leg.cost = round((leg.cost or 0) * await self.fx(cur, currency), 2)
        return leg

    async def hotel(
        self,
        city: str,
        center: LatLng,
        check_in: date,
        check_out: date,
        travellers: int,
        comfort: Comfort,
        currency: str,
    ) -> Stay | None:
        if not self.s.liteapi_api_key:
            return None
        try:
            return await booking.liteapi_hotel(
                self.http,
                self.s.liteapi_api_key,
                city,
                center,
                check_in,
                check_out,
                travellers,
                comfort,
                currency,
            )
        except Exception:
            log.exception("liteapi lookup failed")
            return None

    async def aclose(self) -> None:
        await self.http.aclose()

"""Live prices: Duffel (flights) and LiteAPI (hotels). Search + price only; booking happens on the provider's site."""

from datetime import date, datetime
from urllib.parse import quote_plus, urlencode

from agents.schemas import Comfort, Leg, LegStep, Stay
from agents.tools.http import Http
from agents.tools.osm import City

DUFFEL = "https://api.duffel.com"
LITEAPI = "https://api.liteapi.travel/v3.0"
CABIN = {"budget": "economy", "mid": "economy", "luxury": "business"}
STARS: dict[str, list[float]] = {"budget": [2.0, 2.5, 3.0], "mid": [3.5, 4.0], "luxury": [4.5, 5.0]}


def flights_link(origin: str, dest: str, day: date) -> str:
    return "https://www.google.com/travel/flights?q=" + quote_plus(f"Flights from {origin} to {dest} on {day}")


def hotels_link(city: str, check_in: date, check_out: date, adults: int) -> str:
    return "https://www.booking.com/searchresults.html?" + urlencode(
        {"ss": city, "checkin": check_in, "checkout": check_out, "group_adults": adults}
    )


async def _iata(http: Http, headers: dict[str, str], city: City) -> str | None:
    """Nearest airport/city code to the geocoded city, in the same country (names alone are ambiguous)."""
    data = await http.request(
        "GET",
        f"{DUFFEL}/places/suggestions",
        params={"query": city.name.split(",")[0], "lat": city.lat, "lng": city.lng, "rad": 150_000},
        headers=headers,
        ttl=30 * 86_400,
    )
    for p in data.get("data", []):
        country = p.get("iata_country_code") or ""
        if p.get("iata_code") and (not city.country_code or not country or country == city.country_code):
            return str(p["iata_code"])
    return None


async def duffel_flight(
    http: Http,
    key: str,
    origin: City,
    dest: City,
    day: date,
    travellers: int,
    comfort: Comfort,
) -> tuple[Leg, str] | None:
    """Cheapest offer. Returns (leg with per-person cost in the offer currency, that currency)."""
    headers = {"Authorization": f"Bearer {key}", "Duffel-Version": "v2", "Accept": "application/json"}
    o, d = await _iata(http, headers, origin), await _iata(http, headers, dest)
    if not o or not d or o == d:
        return None
    body = {
        "data": {
            "slices": [{"origin": o, "destination": d, "departure_date": day.isoformat()}],
            "passengers": [{"type": "adult"}] * travellers,
            "cabin_class": CABIN[comfort],
        }
    }
    data = await http.request(
        "POST",
        f"{DUFFEL}/air/offer_requests?return_offers=true&supplier_timeout=20000",
        json_body=body,
        headers=headers,
        ttl=900,
    )
    offers = data.get("data", {}).get("offers", [])
    if not offers:
        return None
    best = min(offers, key=lambda x: float(x["total_amount"]))
    segs = best["slices"][0]["segments"]
    steps = [
        LegStep(
            mode="AIRPLANE",
            line=f"{s['marketing_carrier']['iata_code']}{s['marketing_carrier_flight_number']}",
            from_name=s["origin"]["iata_code"],
            to_name=s["destination"]["iata_code"],
            depart=datetime.fromisoformat(s["departing_at"]),
            duration_min=round(
                (datetime.fromisoformat(s["arriving_at"]) - datetime.fromisoformat(s["departing_at"])).total_seconds()
                / 60
            ),
        )
        for s in segs
    ]
    leg = Leg(
        mode="flight",
        from_name=origin.name,
        to_name=dest.name,
        depart=datetime.fromisoformat(segs[0]["departing_at"]),
        arrive=datetime.fromisoformat(segs[-1]["arriving_at"]),
        cost=float(best["total_amount"]) / travellers,
        cost_is_estimate=False,
        steps=steps,
        provider=f"Duffel · {best['owner']['name']}",
        deep_link=flights_link(origin.name, dest.name, day),
        why=f"cheapest of {len(offers)} live offers, {len(segs) - 1} stop(s)",
    )
    return leg, best["total_currency"]


async def liteapi_hotel(
    http: Http,
    key: str,
    city: str,
    center: tuple[float, float],
    check_in: date,
    check_out: date,
    travellers: int,
    comfort: Comfort,
    currency: str,
) -> Stay | None:
    rooms = max(1, -(-travellers // 2))
    occupancies = [{"adults": travellers // rooms + (1 if i < travellers % rooms else 0)} for i in range(rooms)]
    body = {
        "latitude": center[0],
        "longitude": center[1],
        "radius": 3000,
        "starRating": STARS[comfort],
        "occupancies": occupancies,
        "currency": currency,
        "guestNationality": "US",
        "checkin": check_in.isoformat(),
        "checkout": check_out.isoformat(),
        "maxRatesPerHotel": 1,
        "includeHotelData": True,
        "limit": 40,
    }
    data = await http.request(
        "POST",
        f"{LITEAPI}/hotels/rates",
        json_body=body,
        headers={"X-API-Key": key, "accept": "application/json"},
        ttl=3600,
    )
    hotels = {h["id"]: h for h in data.get("hotels", [])}
    options = []
    for rate in data.get("data", []):
        h = hotels.get(rate["hotelId"])
        if not h or not rate.get("roomTypes"):
            continue
        offer = rate["roomTypes"][0].get("offerRetailRate")
        offer = offer[0] if isinstance(offer, list) else offer
        if offer and offer.get("amount"):
            options.append((h, float(offer["amount"])))
    if not options:
        return None
    nights = max((check_out - check_in).days, 1)
    # budget: cheapest decent; mid: best rating per price; luxury: best rating.
    if comfort == "budget":
        good = [o for o in options if (o[0].get("rating") or 0) >= 7] or options
        h, total = min(good, key=lambda o: o[1])
    elif comfort == "mid":
        h, total = max(options, key=lambda o: (o[0].get("rating") or 6) / (o[1] / nights) ** 0.5)
    else:
        h, total = max(options, key=lambda o: (o[0].get("rating") or 0, -o[1]))
    return Stay(
        city=city,
        name=h["name"],
        lat=h["latitude"],
        lng=h["longitude"],
        check_in=check_in,
        check_out=check_out,
        nightly=total / nights / rooms,
        rooms=rooms,
        stars=h.get("stars"),
        rating=h.get("rating"),
        cost_is_estimate=False,
        provider="LiteAPI",
        deep_link=hotels_link(city, check_in, check_out, travellers),
        photo_url=h.get("main_photo"),
    )

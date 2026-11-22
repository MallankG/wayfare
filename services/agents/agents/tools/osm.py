"""Places from open data: Photon (geocoding), Overpass (OSM POIs), Wikidata (popularity, photos)."""

import logging
import math
from typing import Any
from urllib.parse import quote

import httpx

from agents.schemas import City, PlaceRef
from agents.tools.http import Http

DAY = 86_400
log = logging.getLogger(__name__)
_OSM_TYPES = {"N": "node", "W": "way", "R": "relation", "node": "node", "way": "way", "relation": "relation"}
_KEPT_TAGS = (
    "cuisine",
    "fee",
    "charge",
    "wheelchair",
    "diet:vegetarian",
    "diet:vegan",
    "diet:halal",
    "diet:kosher",
    "diet:gluten_free",
    "addr:street",
    "description",
)


async def geocode_city(http: Http, base: str, query: str) -> City | None:
    data = await http.request("GET", f"{base}/api/", params={"q": query, "limit": 5, "osm_tag": "place"}, ttl=30 * DAY)
    rank = {"city": 0, "town": 1, "municipality": 1, "village": 2}
    feats = data.get("features") or []
    if not feats:
        return None
    best = min(feats, key=lambda f: rank.get(f["properties"].get("osm_value"), 3))  # stable: keeps Photon order
    lng, lat = best["geometry"]["coordinates"]
    return City(query, lat, lng, (best["properties"].get("countrycode") or "").upper())


def _bbox(lat: float, lng: float, radius_m: int) -> str:
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    return f"[bbox:{lat - dlat:.5f},{lng - dlng:.5f},{lat + dlat:.5f},{lng + dlng:.5f}]"


def _category(tags: dict[str, str]) -> str:
    for key in ("tourism", "historic", "amenity", "leisure"):
        if key in tags:
            v = tags[key]
            return {"place_of_worship": "landmark", "marketplace": "market"}.get(v, v)
    return "place"


def _to_place(el: dict, city: str) -> PlaceRef | None:
    tags = el.get("tags", {})
    if "name" not in tags:
        return None
    lat = el.get("lat", el.get("center", {}).get("lat"))
    lng = el.get("lon", el.get("center", {}).get("lon"))
    if lat is None or lng is None:
        return None
    return PlaceRef(
        place_id=f"osm:{el['type']}/{el['id']}",
        name=tags.get("name:en") or tags["name"],
        category=_category(tags),
        lat=lat,
        lng=lng,
        city=city,
        wikidata=tags.get("wikidata"),
        opening_hours=tags.get("opening_hours"),
        website=_http_url(tags.get("website") or tags.get("contact:website")),
        tags={k: tags[k] for k in _KEPT_TAGS if k in tags},
        popularity=_osm_popularity(tags),
    )


def _http_url(url: str | None) -> str | None:
    """OSM tags are free text: keep only http(s) links, never javascript:, data: or bare text."""
    url = (url or "").strip()
    return url if url.lower().startswith(("https://", "http://")) and " " not in url else None


def _osm_popularity(tags: dict[str, str]) -> float:
    """Prior from OSM alone, capped at 0.6 so Wikidata sitelinks (when reachable) decide among famous places."""
    s = 0.2 * ("wikidata" in tags) + 0.15 * ("wikipedia" in tags) + 0.1 * bool(tags.get("heritage"))
    s += 0.05 * (tags.get("tourism") in ("attraction", "museum")) + 0.05 * ("opening_hours" in tags)
    s += 0.05 * bool(tags.get("website") or tags.get("contact:website"))
    s += 0.05 * any(k.startswith("name:") for k in tags)  # translated names: known beyond the neighbourhood
    return round(min(s, 0.6), 3)


def _overpass_ok(data: Any) -> bool:
    """Overpass reports timeouts and memory errors as HTTP 200 with a `remark` and partial results."""
    remark = str(data.get("remark", "")).lower() if isinstance(data, dict) else "bad"
    return "error" not in remark and "timed out" not in remark


async def _overpass(http: Http, urls: str, body: str, ttl: int = 7 * DAY) -> list[dict]:
    """`urls` is a comma-separated list of Overpass endpoints; public instances are slow and flaky, so fall back."""
    last: Exception | None = None
    for url in (u.strip() for u in urls.split(",") if u.strip()):
        try:
            data = await http.request("POST", url, form={"data": body}, ttl=ttl, timeout_s=150, accept=_overpass_ok)
            return data.get("elements", [])
        except (httpx.HTTPError, ValueError) as e:
            last = e
    raise RuntimeError(f"all Overpass endpoints failed: {last}") from last


async def _enrich_wikidata(http: Http, places: list[PlaceRef]) -> None:
    """Popularity and photos are nice-to-have: a Wikidata failure leaves them empty instead of failing the plan."""
    try:
        await _fetch_wikidata(http, places)
    except httpx.HTTPStatusError as e:
        hint = " (Wikimedia needs contact info: set WAYFARE_CONTACT)" if e.response.status_code == 403 else ""
        log.warning("wikidata enrichment skipped: %s%s", e.response.status_code, hint)
    except httpx.HTTPError as e:
        log.warning("wikidata enrichment skipped: %s", e)


async def _fetch_wikidata(http: Http, places: list[PlaceRef]) -> None:
    """Popularity from the number of Wikipedia/Wikimedia sitelinks; photo from P18."""
    ids = sorted({p.wikidata for p in places if p.wikidata and p.wikidata.startswith("Q")})
    info: dict[str, tuple[int, str | None]] = {}
    for i in range(0, len(ids), 50):
        data = await http.request(
            "GET",
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbgetentities",
                "ids": "|".join(ids[i : i + 50]),
                "props": "sitelinks|claims",
                "format": "json",
            },
            ttl=30 * DAY,
        )
        for qid, ent in data.get("entities", {}).items():
            img = None
            for claim in ent.get("claims", {}).get("P18", [])[:1]:
                fname = claim["mainsnak"].get("datavalue", {}).get("value")
                if fname:
                    img = f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(fname)}?width=640"
            info[qid] = (len(ent.get("sitelinks", {})), img)
    for p in places:
        if p.wikidata in info:
            links, img = info[p.wikidata]
            p.popularity = max(p.popularity, round(min(1.0, math.log1p(links) / math.log1p(150)), 3))
            p.photo_url = img


async def attractions(http: Http, url: str, city: City, limit: int = 45, radius_m: int = 6000) -> list[PlaceRef]:
    # bbox filters are far cheaper than around: on public Overpass (around timed out at 67 s; bbox ~30 s)
    body = f"""[out:json][timeout:120]{_bbox(city.lat, city.lng, radius_m)};
(
  nwr[tourism~"^(museum|gallery|viewpoint|zoo|aquarium|theme_park)$"][name];
  nwr[tourism=attraction][name][wikidata];
  nwr[historic][name][wikidata];
  nwr[amenity=place_of_worship][name][wikidata];
  nwr[leisure~"^(park|garden)$"][name][wikidata];
  nwr[amenity=marketplace][name];
);
out center tags;"""
    places = [p for el in await _overpass(http, url, body) if (p := _to_place(el, city.name))]
    # the same museum is often a node and a way; key on name + ~1 km cell so namesakes elsewhere survive
    places = list({(p.name, round(p.lat, 2), round(p.lng, 2)): p for p in places}.values())
    await _enrich_wikidata(http, places)
    places.sort(key=lambda p: (p.popularity, p.opening_hours is not None), reverse=True)
    return places[:limit]


def _restaurant_score(p: PlaceRef, dietary: list[str], interests: list[str]) -> float:
    # shortcut: OSM has no ratings, so rank by data completeness + fit. Swap in a review source if one is added.
    s = 0.0
    for d in dietary:
        if p.tags.get(f"diet:{d.lower()}") in ("yes", "only") or d.lower() in p.tags.get("cuisine", ""):
            s += 3
    s += 2 * bool(p.wikidata) + bool(p.website) + bool(p.opening_hours) + bool(p.tags.get("cuisine"))
    s += any(i.lower() in p.tags.get("cuisine", "") for i in interests)
    return s


async def restaurants(
    http: Http,
    url: str,
    center: tuple[float, float],
    city: str,
    dietary: list[str],
    interests: list[str],
    limit: int = 40,
    radius_m: int = 2500,
) -> list[PlaceRef]:
    kinds = (
        "restaurant|cafe|bar|pub"
        if any("night" in i.lower() or "bar" in i.lower() for i in interests)
        else "restaurant|cafe"
    )
    body = f"""[out:json][timeout:120]{_bbox(center[0], center[1], radius_m)};
nwr[amenity~"^({kinds})$"][name];
out center tags 600;"""
    places = [p for el in await _overpass(http, url, body) if (p := _to_place(el, city))]
    scored = sorted(places, key=lambda p: _restaurant_score(p, dietary, interests), reverse=True)[:limit]
    for p in scored:
        p.popularity = round(min(1.0, _restaurant_score(p, dietary, interests) / 9), 3)
    return scored


async def find_place(http: Http, photon: str, overpass: str, name: str, city: City) -> PlaceRef | None:
    """Resolve a user-named place ("Cervejaria Ramiro") near the city, then pull its OSM tags."""
    data = await http.request(
        "GET",
        f"{photon}/api/",
        params={"q": f"{name}, {city.name}", "lat": city.lat, "lon": city.lng, "limit": 1},
        ttl=30 * DAY,
    )
    feats = data.get("features") or []
    if not feats:
        return None
    props = feats[0]["properties"]
    osm_type = _OSM_TYPES.get(props.get("osm_type", ""))
    if not osm_type or "osm_id" not in props:
        return None
    els = await _overpass(http, overpass, f"[out:json][timeout:25];{osm_type}({props['osm_id']});out center tags;")
    place = _to_place(els[0], city.name) if els else None
    if place is None:
        lng, lat = feats[0]["geometry"]["coordinates"]
        place = PlaceRef(
            place_id=f"osm:{osm_type}/{props['osm_id']}",
            name=props.get("name", name),
            category=props.get("osm_value", "place"),
            lat=lat,
            lng=lng,
            city=city.name,
        )
    await _enrich_wikidata(http, [place])
    place.popularity = max(place.popularity, 0.5)
    return place


async def search(http: Http, photon: str, query: str, city: City, limit: int = 6) -> list[PlaceRef]:
    """Typeahead for the canvas "add a stop" box: Photon, biased to the day's city, POIs only."""
    data = await http.request(
        "GET",
        f"{photon}/api/",
        params={"q": query, "lat": city.lat, "lon": city.lng, "limit": limit * 2},
        ttl=7 * DAY,
    )
    out: list[PlaceRef] = []
    for f in data.get("features") or []:
        props = f["properties"]
        osm_type = _OSM_TYPES.get(props.get("osm_type", ""))
        if not osm_type or props.get("osm_key") == "place" or "name" not in props:
            continue
        lng, lat = f["geometry"]["coordinates"]
        out.append(
            PlaceRef(
                place_id=f"osm:{osm_type}/{props['osm_id']}",
                name=props["name"],
                category=props.get("osm_value", "place"),
                lat=lat,
                lng=lng,
                city=city.name,
                tags={"addr:street": props["street"]} if props.get("street") else {},
            )
        )
    return out[:limit]

"""Scrapbook photos (PRD §5.7): decode → EXIF location and time → EXIF-free WebP copies → match to a trip stop.
Plus 3D landmark models from the OSM 3D Model Repository (3dmr.eu, free, openly licensed)."""

import io
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from agents.schemas import Itinerary, PlaceRef
from agents.tools.geo import haversine_m
from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)
MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 50_000_000  # 48 MP phones fit; a decompression bomb can't take the worker's memory
TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
MATCH_RADIUS_M = 150
MAX_MODEL_BYTES = 30 * 1024 * 1024
MODEL_SEARCH_M = 150

try:  # iPhone photos are HEIC
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass


class BadImage(ValueError):
    pass


@dataclass
class Processed:
    lat: float | None
    lng: float | None
    taken_at: datetime | None
    display: bytes  # ≤2048 px WebP, no metadata
    thumb: bytes  # ≤480 px WebP, no metadata


def _deg(dms: Any, ref: str) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
    except (TypeError, ValueError):
        return None
    v = d + m / 60 + s / 3600
    return -v if ref in ("S", "W") else v


def process(data: bytes) -> Processed:
    """Decoding with Pillow is also the content check: anything that isn't a real image is rejected."""
    if len(data) > MAX_BYTES:
        raise BadImage("photo is larger than 25 MB")
    try:
        img = Image.open(io.BytesIO(data))
        if img.size[0] * img.size[1] > MAX_PIXELS:  # checked before decoding: a tiny file can be a huge image
            raise BadImage("photo dimensions are too large")
        img.draft("RGB", (2048, 2048))  # JPEG: decode at reduced size (we never keep more than 2048 px)
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise BadImage("not a supported image") from e
    exif = img.getexif()
    gps = exif.get_ifd(0x8825)  # GPSInfo
    lat = _deg(gps.get(2), gps.get(1, "N")) if gps else None
    lng = _deg(gps.get(4), gps.get(3, "E")) if gps else None
    if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        lat = lng = None
    raw_time = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, else DateTime
    try:
        taken = datetime.strptime(str(raw_time).strip(), "%Y:%m:%d %H:%M:%S") if raw_time else None
    except ValueError:
        taken = None
    # Shrink in place first: rotating or converting the full-size image would hold 2-3 extra copies of it.
    img.thumbnail((2048, 2048))
    display = ImageOps.exif_transpose(img).convert("RGB")  # bake the camera rotation in, then drop all metadata
    del img

    def webp(im: Image.Image) -> bytes:
        out = io.BytesIO()
        im.save(out, "WEBP", quality=82)
        return out.getvalue()

    thumb = display.copy()
    thumb.thumbnail((480, 480))
    return Processed(lat, lng, taken, webp(display), webp(thumb))


@dataclass
class Placement:
    lat: float | None
    lng: float | None
    place_id: str | None
    place_name: str | None
    slot_id: str | None
    placed_by: str  # match | exif | none


def place_photo(lat: float | None, lng: float | None, taken: datetime | None, it: Itinerary | None) -> Placement:
    """Snap the photo to the stop it was taken at: same place (≤150 m), preferring the stop scheduled at that time.
    Unmatched GPS is rounded to ~100 m so a photo never pins someone's exact doorstep."""
    if lat is None or lng is None:
        return Placement(None, None, None, None, None, "none")
    best: tuple[float, PlaceRef, str | None] | None = None
    if it:
        for d in it.days:
            for s in d.slots:
                if not s.place:
                    continue
                dist = haversine_m((lat, lng), (s.place.lat, s.place.lng))
                if dist > MATCH_RADIUS_M:
                    continue
                on_time = (
                    taken is not None
                    and taken.date() == d.date
                    and (
                        datetime.combine(d.date, s.start) - timedelta(minutes=45)
                        <= taken
                        <= datetime.combine(d.date, s.end) + timedelta(minutes=45)
                    )
                )
                score = dist - (1000 if on_time else 0)
                if best is None or score < best[0]:
                    best = (score, s.place, s.id)
        if best is None and it.context:
            for p in (p for ps in it.context.candidates.values() for p in ps):
                dist = haversine_m((lat, lng), (p.lat, p.lng))
                if dist <= MATCH_RADIUS_M and (best is None or dist < best[0]):
                    best = (dist, p, None)
    if best:
        p = best[1]
        return Placement(p.lat, p.lng, p.place_id, p.name, best[2], "match")
    return Placement(round(lat, 3), round(lng, 3), None, None, None, "exif")


async def find_landmark_model(http: httpx.AsyncClient, lat: float, lng: float) -> tuple[dict, bytes] | None:
    """Nearest 3DMR model within 150 m: (info, glb bytes), or None."""
    r = await http.get(f"https://3dmr.eu/api/search/{lat:.6f}/{lng:.6f}/{MODEL_SEARCH_M}")
    r.raise_for_status()
    ids = r.json()[:5]
    if not ids:
        return None
    infos = [(await http.get(f"https://3dmr.eu/api/info/{i}")).raise_for_status().json() for i in ids]
    info = min(infos, key=lambda x: haversine_m((lat, lng), (x.get("lat", lat), x.get("lon", lng))))
    async with http.stream("GET", f"https://3dmr.eu/api/model/{info['id']}") as res:
        res.raise_for_status()
        if int(res.headers.get("content-length", 0)) > MAX_MODEL_BYTES:
            return None
        data = b""
        async for chunk in res.aiter_bytes():
            data += chunk
            if len(data) > MAX_MODEL_BYTES:
                return None
    if not data.startswith(b"glTF"):
        return None
    return info, data


THREEDMR_LICENSES = {0: "CC0 1.0"}  # other codes: named on the model page, which the credit links to


def model_credit(info: dict) -> str:
    lic = THREEDMR_LICENSES.get(info.get("license", -1), "licence as listed on the model page")
    return (
        f'3D model "{info.get("title", "landmark")}" by OSM user {info.get("author", "unknown")} ({lic}), '
        f"OSM 3D Model Repository: https://3dmr.eu/model/{info['id']}"
    )

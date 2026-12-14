"""Sam and Leo: real API clients that join the room the recording opens, chat, vote and add photos."""

import asyncio
import io
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
import httpx
from PIL import Image

API, DB = "http://localhost:8010", "postgresql://wayfare:wayfare@localhost:5432/wayfare_demo"
SAM = "Yes! I'm vegetarian, and I really want to see Jerónimos Monastery."
LEO = "I can only do 15 to 18 April. And I'm not leaving without Pastéis de Belém."
PHOTOS = [  # file, lat, lng, taken (camera time)
    ("monastery", 38.69790, -9.20670, "2027:04:16 10:20:00"),
    ("tarts", 38.69752, -9.20320, "2027:04:16 11:50:00"),
    ("river", 38.69585, -9.19420, "2027:04:16 14:30:00"),
    ("castle", 38.71390, -9.13340, "2027:04:15 16:10:00"),
    ("viewpoint", 38.71910, -9.13270, "2027:04:17 18:40:00"),
]


def jpeg(name: str, lat: float, lng: float, taken: str) -> bytes:
    im = Image.open(Path(__file__).parent / f"fixtures/{name}.png").convert("RGB")
    dms = lambda v: (int(abs(v)), int(abs(v) * 60 % 60), round(abs(v) * 3600 % 60, 3))  # noqa: E731
    ex = im.getexif()
    ex.get_ifd(0x8769)[0x9003] = taken
    ex.get_ifd(0x8825).update({1: "N", 2: dms(lat), 3: "W", 4: dms(lng)})
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90, exif=ex)
    return buf.getvalue()


async def until(check, timeout: float = 240):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if found := await check():
            return found
        await asyncio.sleep(0.2)
    sys.exit("friends: gave up waiting")


async def main() -> None:
    since = datetime.now(UTC).replace(tzinfo=None)
    db = await asyncpg.connect(DB)
    async with httpx.AsyncClient(base_url=API, timeout=60) as http:
        seen = {r["id"] for r in await db.fetch("select id from trips")}

        async def new_room():
            rows = await db.fetch("select id, room_code from trips where room_code is not null")
            return next((r for r in rows if r["id"] not in seen), None)

        room = await until(new_room)
        trip = f"/trips/{room['id']}"
        print("friends: room", room["room_code"], since, flush=True)

        async def join(name: str) -> dict:
            r = await http.post("/rooms/join", json={"code": room["room_code"], "name": name})
            return {"X-Trip-Key": r.raise_for_status().json()["key"]}

        await asyncio.sleep(1.5)
        sam = await join("Sam")
        await asyncio.sleep(0.9)
        leo = await join("Leo")

        async def view() -> dict:
            return (await http.get(trip, headers=sam)).json()

        async def maya_spoke():
            return any(m["role"] == "user" for m in (await view())["messages"])

        await until(maya_spoke)
        await asyncio.sleep(1.0)
        await http.post(f"{trip}/messages", json={"text": SAM}, headers=sam)
        await asyncio.sleep(1.7)
        await http.post(f"{trip}/messages", json={"text": LEO}, headers=leo)

        async def options():
            return (await view())["variants"]

        variants = await until(options)
        pick = next(v for v in variants if v["label"].startswith("Food"))
        await asyncio.sleep(2.2)
        await http.post(f"{trip}/variants/{pick['id']}/vote", headers=sam)

        async def decided():
            return (await view())["itinerary"]

        await until(decided)
        files = [("files", (f"{p[0]}.jpg", jpeg(*p), "image/jpeg")) for p in PHOTOS]
        r = await http.post(f"{trip}/photos", files=files, headers=leo)
        print("friends: photos", r.status_code, flush=True)
    await db.close()


asyncio.run(main())

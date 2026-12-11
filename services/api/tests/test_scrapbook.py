"""Scrapbook: EXIF handling, matching photos to stops, the upload → map flow, landmark models, chat-app photos."""

import io
from datetime import datetime, time

import httpx
from agents.concierge import ConciergeDecision
from agents.schemas import DayPlanDraft, TripBrief
from PIL import Image
from tests.fakes import FakeLLM, lisbon_brief
from tests.test_graph import sensible_plan

from api.photos import place_photo, process


def jpeg(lat: float | None = None, lng: float | None = None, taken: str | None = None, size=(1200, 800)) -> bytes:
    img = Image.new("RGB", size, (200, 120, 40))
    exif = Image.Exif()
    if lat is not None and lng is not None:

        def dms(v: float) -> tuple:
            v = abs(v)
            d, m = int(v), int((v - int(v)) * 60)
            return (float(d), float(m), round(((v - d) * 60 - m) * 60, 4))

        exif[0x8825] = {1: "N" if lat >= 0 else "S", 2: dms(lat), 3: "E" if lng >= 0 else "W", 4: dms(lng)}
    if taken:
        exif[306] = taken
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_process_reads_gps_and_time_and_strips_metadata():
    p = process(jpeg(38.6916, -9.2160, "2026:12:01 10:15:00", size=(4000, 3000)))
    assert abs(p.lat - 38.6916) < 1e-3 and abs(p.lng + 9.2160) < 1e-3
    assert p.taken_at == datetime(2026, 12, 1, 10, 15)
    for blob, limit in ((p.display, 2048), (p.thumb, 480)):
        out = Image.open(io.BytesIO(blob))
        assert out.format == "WEBP" and max(out.size) <= limit and not out.getexif()  # no GPS leaks out


def test_process_rejects_non_images():
    import pytest

    from api.photos import BadImage

    with pytest.raises(BadImage):
        process(b"<html>not a photo</html>")


async def planned_itinerary():
    from agents.graph import build_graph
    from tests.fakes import FakeTools

    out = await build_graph().ainvoke(
        {"brief": lisbon_brief()},
        config={"configurable": {"tools": FakeTools(), "llm": FakeLLM({DayPlanDraft: sensible_plan})}},
    )
    return out["itinerary"]


async def test_place_photo_prefers_the_stop_scheduled_at_that_time():
    it = await planned_itinerary()
    slot = it.days[0].slots[0]
    taken = datetime.combine(it.days[0].date, slot.start)
    near = place_photo(slot.place.lat + 0.0003, slot.place.lng, taken, it)  # ~33 m away
    assert (near.place_id, near.slot_id, near.placed_by) == (slot.place.place_id, slot.id, "match")
    assert (near.lat, near.lng) == (slot.place.lat, slot.place.lng)  # snapped to the place, not the exact GPS
    far = place_photo(41.15, -8.61, datetime.combine(it.days[0].date, time(12)), it)  # Porto
    assert far.placed_by == "exif" and far.lat == 41.15 and far.place_id is None
    assert place_photo(None, None, None, it).placed_by == "none"


async def plan_trip(h) -> tuple[str, dict]:
    r = await h.client.post("/trips")
    tid, key = r.json()["trip_id"], {"X-Trip-Key": r.json()["key"]}
    h.deps["llm"] = FakeLLM(
        {
            ConciergeDecision: lambda _: ConciergeDecision(
                action="plan", reply="ok", quick_replies=[], request="Lisbon"
            ),
            TripBrief: lambda _: lisbon_brief(),
            DayPlanDraft: sensible_plan,
        }
    )
    await h.client.post(f"/trips/{tid}/messages", json={"text": "Lisbon"}, headers=key)
    await h.drain()
    return tid, key


async def test_upload_place_pin_and_delete(harness):
    tid, key = await plan_trip(harness)
    it = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["itinerary"]["data"]
    stop = it["days"][0]["slots"][0]["place"]
    files = [
        ("files", ("a.jpg", jpeg(stop["lat"], stop["lng"]), "image/jpeg")),
        ("files", ("b.jpg", jpeg(), "image/jpeg")),
    ]
    r = await harness.client.post(f"/trips/{tid}/photos", files=files, headers=key)
    assert r.status_code == 202 and len(r.json()["photo_ids"]) == 2
    await harness.drain()
    book = (await harness.client.get(f"/trips/{tid}/scrapbook", headers=key)).json()
    assert [(p["name"], len(p["photos"])) for p in book["places"]] == [(stop["name"], 1)]
    assert len(book["unplaced"]) == 1 and book["pending"] == []
    loose = book["unplaced"][0]["id"]
    assert all(k.endswith((".webp", "original")) for k in harness.deps["storage"].objects)

    r = await harness.client.patch(
        f"/trips/{tid}/photos/{loose}", headers=key, json={"place_id": stop["place_id"], "caption": "sunset"}
    )
    assert r.status_code == 200
    await harness.drain()
    book = (await harness.client.get(f"/trips/{tid}/scrapbook", headers=key)).json()
    assert len(book["places"][0]["photos"]) == 2 and book["unplaced"] == []
    assert {p["caption"] for p in book["places"][0]["photos"]} == {"", "sunset"}
    bad = await harness.client.patch(f"/trips/{tid}/photos/{loose}", headers=key, json={"place_id": "osm:node/1234567"})
    assert bad.status_code == 422

    assert (await harness.client.delete(f"/trips/{tid}/photos/{loose}", headers=key)).status_code == 200
    assert not any(loose in k for k in harness.deps["storage"].objects)  # every copy is gone


async def test_upload_validation_and_privacy(harness):
    tid, key = await plan_trip(harness)
    r = await harness.client.post(
        f"/trips/{tid}/photos", headers=key, files=[("files", ("x.gif", b"GIF89a", "image/gif"))]
    )
    assert r.status_code == 415
    r = await harness.client.post(
        f"/trips/{tid}/photos", headers=key, files=[("files", ("fake.jpg", b"<script>", "image/jpeg"))]
    )
    await harness.drain()
    book = (await harness.client.get(f"/trips/{tid}/scrapbook", headers=key)).json()
    assert book["pending"][0]["status"] == "failed"  # content is checked, not just the declared type
    share = (await harness.client.get(f"/trips/{tid}/share", headers=key)).json()["sig"]
    assert (await harness.client.get(f"/trips/{tid}/scrapbook", params={"sig": share})).status_code == 403


async def test_landmark_model_is_found_once_and_served(harness):
    calls: list[str] = []

    def threedmr(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if "/api/search/" in req.url.path:
            return httpx.Response(200, json=[4])
        if req.url.path == "/api/info/4":
            return httpx.Response(200, json={"id": 4, "title": "Belém Tower", "lat": 38.6916, "lon": -9.216})
        return httpx.Response(200, content=b"glTF" + b"\0" * 100)

    harness.deps["web"] = httpx.AsyncClient(transport=httpx.MockTransport(threedmr))
    tid, key = await plan_trip(harness)
    stop = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["itinerary"]["data"]["days"][0]["slots"][0]
    for name in ("a.jpg", "b.jpg"):
        await harness.client.post(
            f"/trips/{tid}/photos",
            headers=key,
            files=[("files", (name, jpeg(stop["place"]["lat"], stop["place"]["lng"]), "image/jpeg"))],
        )
        await harness.drain()
    model = (await harness.client.get(f"/trips/{tid}/scrapbook", headers=key)).json()["places"][0]["model"]
    assert model["url"] == "/landmarks/4.glb" and "3dmr.eu" in model["attribution"]
    assert calls.count("/api/model/4") == 1  # looked up once per place, then served from our copy
    glb = await harness.client.get("/landmarks/4.glb")
    assert glb.status_code == 200 and glb.content.startswith(b"glTF")
    assert (await harness.client.get("/landmarks/..%2Fsecret.glb")).status_code == 404


async def test_telegram_photo_goes_to_the_scrapbook(harness):
    from test_channels import Recorder

    from api.channels.telegram import Telegram

    rec = Recorder(Telegram("t", "WayfareBot"))
    photo_bytes = jpeg(38.7, -9.14)

    async def fetch(ref: str) -> bytes:
        assert ref == "BIG"
        return photo_bytes

    rec.fetch_photo = fetch  # type: ignore[attr-defined]
    harness.deps["channels"] = {"telegram": rec}
    harness.deps["settings"].telegram_secret = "s"
    update = {
        "update_id": 9,
        "message": {
            "message_id": 9,
            "caption": "@WayfareBot",
            "chat": {"id": -1, "type": "group"},
            "from": {"id": 7, "first_name": "Alice"},
            "photo": [{"file_id": "SMALL", "file_size": 10}, {"file_id": "BIG", "file_size": 999}],
        },
    }
    r = await harness.client.post("/webhooks/telegram", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": "s"})
    assert r.status_code == 200
    await harness.drain()
    assert rec.sent == ["📸 Added 1 photo to the trip scrapbook."]
    assert any(k.endswith("display.webp") for k in harness.deps["storage"].objects)


async def test_scrapbook_pdf_uses_a_private_signature(harness):
    from api.jobs import scrapbook_sig, share_sig

    tid, key = await plan_trip(harness)
    r = await harness.client.get(f"/trips/{tid}/scrapbook.pdf", headers=key)
    assert r.status_code == 200 and b"/print/" in r.content and b"/scrapbook?psig=" in r.content
    secret = harness.deps["settings"].share_secret
    ok = await harness.client.get(f"/trips/{tid}/scrapbook", params={"psig": scrapbook_sig(secret, tid)})
    assert ok.status_code == 200
    public = await harness.client.get(f"/trips/{tid}/scrapbook", params={"psig": share_sig(secret, tid)})
    assert public.status_code == 403  # the public share signature doesn't open the private scrapbook


def test_review_fixes_images_and_credit():
    import pytest

    from api.photos import BadImage, model_credit

    huge = io.BytesIO()
    Image.new("L", (8000, 8000)).save(huge, "PNG")  # tiny file, 64 MP image
    with pytest.raises(BadImage, match="too large"):
        process(huge.getvalue())
    # shrinking before rotating: a portrait photo (EXIF orientation 6) still comes out portrait and ≤2048 px
    tall = io.BytesIO()
    im = Image.new("RGB", (4000, 3000))
    exif = im.getexif()
    exif[0x0112] = 6
    im.save(tall, "JPEG", exif=exif)
    out = process(tall.getvalue())
    assert Image.open(io.BytesIO(out.display)).size == (1536, 2048)
    assert max(Image.open(io.BytesIO(out.thumb)).size) == 480
    credit = model_credit({"id": 4, "title": "Eiffel Tower", "author": "5556374", "license": 0})
    assert "OSM user 5556374" in credit and "CC0 1.0" in credit and "https://3dmr.eu/model/4" in credit


async def test_originals_are_dropped_and_failures_never_stick(harness):
    tid, key = await plan_trip(harness)
    await harness.client.post(
        f"/trips/{tid}/photos", headers=key, files=[("files", ("a.jpg", jpeg(38.7, -9.14), "image/jpeg"))]
    )
    await harness.drain()
    keys = list(harness.deps["storage"].objects)
    assert keys and not any(k.endswith("/original") for k in keys)  # only the EXIF-free copies remain

    async def broken(_key: str) -> bytes:
        raise RuntimeError("storage down")

    harness.deps["storage"].get = broken  # type: ignore[method-assign]
    await harness.client.post(f"/trips/{tid}/photos", headers=key, files=[("files", ("b.jpg", jpeg(), "image/jpeg"))])
    await harness.drain()
    book = (await harness.client.get(f"/trips/{tid}/scrapbook", headers=key)).json()
    assert [p["status"] for p in book["pending"]] == ["failed"]


async def test_capped_download_and_imessage_group_photos():
    import pytest

    from api.channels import capped_download
    from api.channels.imessage import IMessage

    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 2000)))
    assert len(await capped_download(client, "https://x/y", limit=5000)) == 2000
    with pytest.raises(ValueError):
        await capped_download(client, "https://x/y", limit=1000)
    im = IMessage("http://mac", "pw")
    msg = {
        "type": "new-message",
        "data": {
            "guid": "g",
            "text": "",
            "isFromMe": False,
            "handle": {"address": "+1"},
            "chats": [{"guid": "iMessage;+;chat1"}],
            "attachments": [{"guid": "A", "mimeType": "image/jpeg"}],
        },
    }
    assert im.parse(msg).photos == []  # a group's photos stay private unless sent to Wayfare
    msg["data"]["text"] = "wayfare add this"
    assert im.parse(msg).photos == ["A"]


async def test_nearest_landmark_model_wins():
    from api.photos import find_landmark_model

    infos = {"7": {"id": 7, "lat": 48.861, "lon": 2.300}, "4": {"id": 4, "lat": 48.8583, "lon": 2.2945}}

    def handler(req: httpx.Request) -> httpx.Response:
        if "/api/search/" in req.url.path:
            return httpx.Response(200, json=[7, 4])
        if req.url.path.startswith("/api/info/"):
            return httpx.Response(200, json=infos[req.url.path.rsplit("/", 1)[1]])
        assert req.url.path == "/api/model/4"
        return httpx.Response(200, content=b"glTF....")

    found = await find_landmark_model(httpx.AsyncClient(transport=httpx.MockTransport(handler)), 48.8583, 2.2945)
    assert found and found[0]["id"] == 4


async def test_limits_are_per_member_and_llm_runs_are_capped(harness, monkeypatch):
    from api import jobs, limits

    monkeypatch.setitem(limits.LIMITS, "edit", (2, 60))
    tid, key = await plan_trip(harness)
    other = (await harness.client.post("/trips")).json()
    other_key = {"X-Trip-Key": other["key"]}
    places = f"/trips/{tid}/places?q=museum"
    assert [(await harness.client.get(places, headers=key)).status_code for _ in range(3)] == [200, 200, 429]
    # same IP, different member: their own budget (friends on one Wi-Fi don't block each other)
    r = await harness.client.get(f"/trips/{other['trip_id']}/places?q=museum", headers=other_key)
    assert r.status_code != 429  # (404: that trip has no itinerary yet)

    monkeypatch.setattr(jobs, "LLM_RUNS_PER_HOUR", 0)  # the deployment-wide cap that protects the Groq quota
    await harness.client.post(f"/trips/{tid}/messages", json={"text": "make it slower"}, headers=key)
    await harness.drain()
    msgs = (await harness.client.get(f"/trips/{tid}", headers=key)).json()["messages"]
    assert "try again in a few minutes" in msgs[-1]["text"]


async def test_pdfs_are_stored_once_and_reused(harness):
    tid, key = await plan_trip(harness)
    renders = []
    real = harness.deps["render_pdf"]

    async def counting(url: str) -> bytes:
        renders.append(url)
        return await real(url)

    harness.deps["render_pdf"] = counting
    a = await harness.client.get(f"/trips/{tid}/pdf", headers=key)
    b = await harness.client.get(f"/trips/{tid}/pdf", headers=key)
    assert a.status_code == b.status_code == 200 and a.content == b.content and len(renders) == 1  # cached in storage
    s1 = await harness.client.get(f"/trips/{tid}/scrapbook.pdf", headers=key)
    s2 = await harness.client.get(f"/trips/{tid}/scrapbook.pdf", headers=key)
    assert s1.status_code == s2.status_code == 200 and len(renders) == 2
    await harness.client.post(
        f"/trips/{tid}/photos", headers=key, files=[("files", ("a.jpg", jpeg(38.7, -9.14), "image/jpeg"))]
    )
    await harness.drain()
    await harness.client.get(f"/trips/{tid}/scrapbook.pdf", headers=key)  # a new photo: a new PDF, the old one goes
    assert len(renders) == 3
    assert len([k for k in harness.deps["storage"].objects if k.startswith(f"exports/scrapbook/{tid}/")]) == 1

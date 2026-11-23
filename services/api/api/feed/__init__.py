"""Ready-made itineraries for popular trips (M6): browse them, then copy one into your own trip and change anything.

Templates are content in git (`data/{slug}.json`), synced into the `templates` table when the API starts, so every
deploy carries the feed with no scripts to run against production. `python -m api.feed` makes new ones."""

import asyncio
import dataclasses
import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agents.schemas import Itinerary
from agents.validator import validate
from pydantic import BaseModel
from sqlalchemy import delete, select, text

from api.db import Template

DATA = Path(__file__).parent / "data"
FEED_TTL_S = 60


def _shift(obj: Any, delta: timedelta) -> None:
    """Move every date and datetime in a model tree by `delta` (times of day stay put)."""
    if isinstance(obj, BaseModel):
        items = [(n, getattr(obj, n)) for n in type(obj).model_fields]
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        items = [(f.name, getattr(obj, f.name)) for f in dataclasses.fields(obj)]
    elif isinstance(obj, list):
        for x in obj:
            _shift(x, delta)
        return
    elif isinstance(obj, dict):
        for x in obj.values():
            _shift(x, delta)
        return
    else:
        return
    for name, value in items:
        if isinstance(value, date):  # datetime is a date too
            object.__setattr__(obj, name, value + delta)  # dataclasses may be frozen
        else:
            _shift(value, delta)


def start_for(template_start: date, today: date | None = None) -> date:
    """Default start: three weeks out, on the same weekday as the template, so opening hours still line up."""
    first = (today or date.today()) + timedelta(days=21)
    return first + timedelta(days=(template_start.weekday() - first.weekday()) % 7)


def shifted(it: Itinerary, start: date) -> Itinerary:
    """The template moved to start on `start`. Forecasts are dropped (they were for other dates); a weekday change
    re-runs the deterministic checks, because opening hours depend on the day of the week."""
    out = it.model_copy(deep=True)
    delta = start - out.brief.start
    _shift(out, delta)
    for d in out.days:
        d.weather = None
    if delta.days % 7 and out.context:
        out.validation = validate(out, out.context.windows, out.context.must_visit)
    return out


def summary(it: Itinerary) -> str:
    themes = [d.theme for d in it.days if d.theme]
    return " · ".join(themes[:3]) or f"{len(it.days)} days in {', '.join(it.brief.destinations)}"


def cover(it: Itinerary) -> str | None:
    places = [s.place for d in it.days for s in d.slots if s.place and s.place.photo_url]
    return max(places, key=lambda p: p.popularity).photo_url if places else None


def row_from_file(path: Path) -> Template:
    raw = path.read_bytes()
    doc = json.loads(raw)
    it = Itinerary.model_validate(doc["itinerary"])
    return Template(
        slug=path.stem,
        title=doc.get("title") or " → ".join(d.split(",")[0] for d in it.brief.destinations),
        summary=doc.get("summary") or summary(it),
        tags=doc.get("tags", []),
        destinations=[d.split(",")[0] for d in it.brief.destinations],
        days=len(it.days),
        total_pp=it.total_pp,
        currency=it.brief.currency,
        comfort=it.brief.comfort,
        pace=it.brief.pace,
        cover_url=cover(it),
        data=it.model_dump(mode="json"),
        content_hash=hashlib.sha256(raw).hexdigest(),
    )


def _hashes(folder: Path) -> dict[str, tuple[Path, str]]:
    return {p.stem: (p, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(folder.glob("*.json"))}


async def sync_templates(sessions: Any, folder: Path = DATA) -> int:
    """Make the table match the files: insert new, update changed (by content hash), delete removed. Only changed
    files are parsed, one at a time, so startup memory stays flat as the feed grows. Use counts survive updates."""
    files = await asyncio.to_thread(_hashes, folder)
    changed = 0
    async with sessions() as s:
        if s.bind.dialect.name == "postgresql":  # API instances booting together sync one at a time
            await s.execute(text("SELECT pg_advisory_xact_lock(4207010)"))
        have = dict((await s.execute(select(Template.slug, Template.content_hash))).all())
        for slug, (path, digest) in files.items():
            if have.get(slug) == digest:
                continue
            row = await asyncio.to_thread(row_from_file, path)
            if existing := await s.get(Template, slug):
                row.uses = existing.uses
            await s.merge(row)
            changed += 1
        if gone := set(have) - set(files):
            await s.execute(delete(Template).where(Template.slug.in_(gone)))
            changed += len(gone)
        await s.commit()
    _cache.clear()
    _details.clear()
    return changed


CARD_COLUMNS = (
    Template.slug,
    Template.title,
    Template.summary,
    Template.tags,
    Template.destinations,
    Template.days,
    Template.total_pp,
    Template.currency,
    Template.comfort,
    Template.pace,
    Template.cover_url,
    Template.uses,
)
_cache: dict[str, tuple[float, list[dict]]] = {}


async def cards(sessions: Any) -> list[dict]:
    """Every template's card, most used first. Never loads itinerary bodies; cached in-process for a minute (the
    feed is the same for everyone, and it's a few KB)."""
    hit = _cache.get("all")
    if hit and time.monotonic() - hit[0] < FEED_TTL_S:
        return hit[1]
    async with sessions() as s:
        rows = (await s.execute(select(*CARD_COLUMNS).order_by(Template.uses.desc(), Template.slug))).all()
    out = [dict(r._mapping) for r in rows]
    _cache["all"] = (time.monotonic(), out)
    return out


def matches(card: dict, q: str | None, tag: str | None) -> bool:
    if tag and tag not in card["tags"]:
        return False
    if q:
        hay = " ".join([card["title"], card["summary"], *card["destinations"], *card["tags"]]).lower()
        return all(word in hay for word in q.lower().split())
    return True


_details: dict[str, tuple[float, dict]] = {}
MAX_DETAILS = 24  # ~70 KB each


async def detail(sessions: Any, slug: str) -> dict | None:
    """A template's card plus its itinerary without the planning context (half the bytes; not needed to view).
    Cached per slug for a minute and bounded, so a busy detail page doesn't re-read 150 KB rows from Postgres."""
    hit = _details.get(slug)
    if hit and time.monotonic() - hit[0] < FEED_TTL_S:
        return hit[1]
    async with sessions() as s:
        row = await s.get(Template, slug)
    if row is None:
        return None
    out = {**{c.key: getattr(row, c.key) for c in CARD_COLUMNS}, "itinerary": preview(row.data)}
    if len(_details) >= MAX_DETAILS:
        _details.pop(next(iter(_details)))
    _details[slug] = (time.monotonic(), out)
    return out


def preview(data: dict) -> dict:
    return {k: v for k, v in data.items() if k != "context"}

"""Make feed templates.

    uv run python -m api.feed generate [--only SLUG]        plan popular.yaml trips with the real agents
    uv run python -m api.feed publish TRIP_ID SLUG [--tags a,b] [--title T]   an existing trip's current plan

Both write api/feed/data/{slug}.json. Commit it: the API loads the folder on startup."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import yaml
from agents.cli import load_dotenv
from agents.graph import build_graph
from agents.llm import GroqLLM
from agents.schemas import Itinerary
from agents.tools import Tools

from api.feed import DATA

HERE = Path(__file__).parent


def write(slug: str, it: Itinerary, tags: list[str], title: str | None = None) -> Path:
    """Templates are public: strip anything personal a person may have typed on the canvas, and the weather
    (a forecast for dates nobody using the template will travel on)."""
    for d in it.days:
        d.weather = None
        for s in d.slots:
            s.notes = None
    path = DATA / f"{slug}.json"
    doc = {"title": title, "tags": tags, "itinerary": it.model_dump(mode="json")}
    path.write_text(json.dumps({k: v for k, v in doc.items() if v is not None}, ensure_ascii=False, indent=1))
    return path


async def generate(only: str | None) -> int:
    trips = [t for t in yaml.safe_load((HERE / "popular.yaml").read_text()) if not only or t["slug"] == only]
    tools = Tools()
    llm = GroqLLM(tools.s)
    failed = 0
    try:
        for t in trips:  # one at a time: gentle on the free LLM tier and the public map services
            try:
                out = await build_graph().ainvoke(
                    {"request": t["request"]}, config={"configurable": {"tools": tools, "llm": llm}}
                )
                it: Itinerary = out["itinerary"]
                errors = [i.message for i in it.validation.issues if i.severity == "error"]
                if errors:
                    print(f"✗ {t['slug']}: validator: {errors[0]} (not written)")
                    failed += 1
                    continue
                path = write(t["slug"], it, t["tags"])
                print(f"✓ {t['slug']}: {len(it.days)} days, {it.total_pp:.0f} {it.brief.currency} pp → {path}")
            except Exception as e:
                print(f"✗ {t['slug']}: {type(e).__name__}: {e}")
                failed += 1
    finally:
        await tools.aclose()
    return 1 if failed else 0


async def publish(trip_id: str, slug: str, tags: list[str], title: str | None) -> int:
    from api.db import ItineraryRow, Settings, Trip, make_engine

    engine, sessions = make_engine(Settings().database_url)
    async with sessions() as s:
        trip = await s.get(Trip, trip_id)
        row = await s.get(ItineraryRow, trip.active_itinerary_id) if trip and trip.active_itinerary_id else None
    await engine.dispose()
    if row is None:
        print("no such trip, or it has no itinerary yet")
        return 1
    it = Itinerary.model_validate(row.data)
    print(f"✓ {write(slug, it, tags, title)}")
    if errors := [i.message for i in it.validation.issues if i.severity == "error"]:
        print(f"  ⚠ {len(errors)} validator issue(s) ship with it, e.g. {errors[0]}. Fix them on the canvas first?")
    return 0


def main() -> int:
    load_dotenv(HERE.parents[3] / ".env")
    p = argparse.ArgumentParser(prog="python -m api.feed")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--only")
    pub = sub.add_parser("publish")
    pub.add_argument("trip_id")
    pub.add_argument("slug")
    pub.add_argument("--tags", default="")
    pub.add_argument("--title")
    a = p.parse_args()
    if a.cmd == "generate":
        return asyncio.run(generate(a.only))
    return asyncio.run(publish(a.trip_id, a.slug, [t for t in a.tags.split(",") if t], a.title))


if __name__ == "__main__":
    sys.exit(main())

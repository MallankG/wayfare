"""Create a trip from a saved itinerary JSON (demo / UI work without an LLM key).

    uv run python -m api.seed path/to/itinerary.json          → a solo trip with that itinerary
    uv run python -m api.seed path/to/itinerary.json --room   → a 2-person room voting on 3 variants

Prints workspace links that carry each member's key in the URL fragment.
"""

import asyncio
import secrets
import sys
from pathlib import Path

from agents.cli import load_dotenv
from agents.schemas import Itinerary

from api.db import Member, Message, Settings, Trip, create_schema, make_engine, new_id
from api.jobs import save_variants, save_version
from api.main import ENV_FILE, _room_code
from api.trips import hash_token

VARIANTS = [("Budget-smart", 0.82), ("Balanced", 1.0), ("Food lover's", 1.12)]


async def seed(raw_json: str, room: bool) -> list[str]:
    load_dotenv(ENV_FILE)
    it = Itinerary.model_validate_json(raw_json)
    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    await create_schema(engine)
    names = ["Alice", "Bob"] if room else ["You"]
    keys = [secrets.token_urlsafe(24) for _ in names]
    async with sessions() as s:
        title = " → ".join(d.split(",")[0] for d in it.brief.destinations)
        trip = Trip(id=new_id(), title=title, room_code=_room_code() if room else None)
        s.add(trip)
        await s.flush()
        for i, (name, key) in enumerate(zip(names, keys, strict=True)):
            s.add(
                Member(
                    id=new_id(),
                    trip_id=trip.id,
                    display_name=name,
                    role="organiser" if i == 0 else "member",
                    token_hash=hash_token(key),
                )
            )
        if room:
            s.add(Message(trip_id=trip.id, role="user", author="Alice", text="(seeded room)"))
            variants = []
            for label, scale in VARIANTS:  # demo variants: same days, different label and price level
                v = it.model_copy(deep=True)
                v.brief.label, v.total_pp = label, round(it.total_pp * scale, 2)
                v.cost_breakdown = {k: round(x * scale, 2) for k, x in it.cost_breakdown.items()}
                variants.append(v)
            await save_variants(s, trip, new_id(), variants)
        else:
            s.add(Message(trip_id=trip.id, role="user", author="You", text="(seeded trip)"))
            await save_version(s, trip, it, {"type": "seed"}, "agent")
        await s.commit()
    await engine.dispose()
    links = [f"{name}: {settings.web_url}/t/{trip.id}#key={key}" for name, key in zip(names, keys, strict=True)]
    return links + ([f"room code: {trip.room_code}"] if room else [])


if __name__ == "__main__":
    print("\n".join(asyncio.run(seed(Path(sys.argv[1]).read_text(), "--room" in sys.argv))))

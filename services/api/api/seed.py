"""Create a trip from a saved itinerary JSON (demo / UI work without an LLM key).

uv run python -m api.seed path/to/itinerary.json   →  prints the workspace URL with its edit key
"""

import asyncio
import secrets
import sys
from pathlib import Path

from agents.cli import load_dotenv
from agents.schemas import Itinerary

from api.db import Message, Settings, Trip, create_schema, make_engine, new_id
from api.jobs import save_version
from api.main import ENV_FILE, hash_key


async def seed(raw_json: str) -> str:
    load_dotenv(ENV_FILE)
    it = Itinerary.model_validate_json(raw_json)
    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    await create_schema(engine)
    key = secrets.token_urlsafe(24)
    async with sessions() as s:
        trip = Trip(
            id=new_id(), key_hash=hash_key(key), title=" → ".join(d.split(",")[0] for d in it.brief.destinations)
        )
        s.add(trip)
        await s.flush()
        s.add(Message(trip_id=trip.id, role="user", text="(seeded trip)"))
        await save_version(s, trip.id, it, {"type": "seed"}, "agent")
        await s.commit()
    await engine.dispose()
    return f"{settings.web_url}/t/{trip.id}#key={key}"


if __name__ == "__main__":
    print(asyncio.run(seed(Path(sys.argv[1]).read_text())))

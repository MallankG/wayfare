import asyncio

import httpx
import pytest
from sqlalchemy import event

from api.db import Settings, create_schema, make_engine
from api.events import InlineQueue, MemoryEventLog
from api.jobs import chat_turn, export_to_chat, render_pdf
from api.live import MemoryBroadcaster
from api.main import app


class Harness:
    def __init__(self, client: httpx.AsyncClient, deps: dict):
        self.client, self.deps = client, deps

    async def drain(self) -> None:
        await asyncio.gather(*list(self.deps["queue"].tasks))


@pytest.fixture
async def harness(tmp_path, monkeypatch):
    from tests.fakes import FakeTools  # agents' offline tools

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("WAYFARE_ENV", "dev")
    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    event.listen(engine.sync_engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    await create_schema(engine)

    async def fake_pdf(url: str) -> bytes:
        return b"%PDF-1.7 " + url.encode()

    ctx = {
        "settings": settings,
        "sessions": sessions,
        "events": MemoryEventLog(),
        "live": MemoryBroadcaster(),
        "channels": {},
        "tools": FakeTools(),
        "llm": None,
        "render_pdf": fake_pdf,
    }
    ctx["queue"] = InlineQueue(
        {"chat_turn": chat_turn, "render_pdf": render_pdf, "export_to_chat": export_to_chat}, ctx
    )
    app.state.deps = ctx
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        yield Harness(client, ctx)
    app.state.deps = None
    await engine.dispose()

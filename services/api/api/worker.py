"""arq worker: `uv run arq api.worker.WorkerSettings`."""

import logging
import os
from pathlib import Path
from typing import Any

import httpx
from agents.cli import load_dotenv
from agents.llm import GroqLLM, LLMError
from agents.tools import Tools
from arq.connections import RedisSettings

from api.channels import build_channels
from api.db import PgStore, Settings, make_engine
from api.events import ArqQueue, RedisEventLog
from api.jobs import (
    chat_turn,
    export_to_chat,
    import_chat_photo,
    itinerary_pdf,
    landmark_for,
    playwright_pdf,
    process_photo,
    render_pdf,
    render_scrapbook_pdf,
    scrapbook_pdf,
)
from api.limits import RedisLimiter
from api.live import RedisBroadcaster
from api.storage import Storage

logging.basicConfig(level=logging.INFO)


async def startup(ctx: dict[str, Any]) -> None:
    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    tools = Tools(store=PgStore(sessions))  # response cache in Postgres: survives sleep, shared
    storage = Storage()
    await storage.ensure_bucket()
    try:
        llm = GroqLLM(tools.s)
    except LLMError as e:  # still serve PDF jobs; chat turns explain what's missing
        logging.warning("chat disabled: %s", e)
        llm = None
    ctx.update(
        settings=settings,
        engine=engine,
        sessions=sessions,
        events=RedisEventLog(ctx["redis"]),
        queue=ArqQueue(ctx["redis"]),
        limits=RedisLimiter(ctx["redis"]),
        live=RedisBroadcaster(ctx["redis"]),
        channels=build_channels(settings),
        tools=tools,
        llm=llm,
        render_pdf=playwright_pdf,
        storage=storage,
        web=httpx.AsyncClient(timeout=60, headers={"User-Agent": tools.s.user_agent}, follow_redirects=True),
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    if "web" in ctx:
        await ctx["web"].aclose()
    if "tools" in ctx:
        await ctx["tools"].aclose()
    if "engine" in ctx:
        await ctx["engine"].dispose()


load_dotenv(Path(__file__).resolve().parents[3] / ".env")  # repo-root .env in dev; real env vars win


class WorkerSettings:
    functions = [
        chat_turn,
        render_pdf,
        export_to_chat,
        process_photo,
        import_chat_photo,
        landmark_for,
        render_scrapbook_pdf,
        itinerary_pdf,
        scrapbook_pdf,
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(Settings().redis_url)
    job_timeout = 600
    max_jobs = int(os.environ.get("WORKER_MAX_JOBS", "4"))  # 2 on a 512 MB instance: each PDF is a Chromium
    keep_result = 60  # results (PDF bytes) are read right away; don't hold them in a 25 MB Redis

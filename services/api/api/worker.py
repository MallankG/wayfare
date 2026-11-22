"""arq worker: `uv run arq api.worker.WorkerSettings`."""

import logging
from pathlib import Path
from typing import Any

from agents.cli import load_dotenv
from agents.llm import GroqLLM, LLMError
from agents.tools import Tools
from arq.connections import RedisSettings

from api.channels import build_channels
from api.db import Settings, create_schema, make_engine
from api.events import ArqQueue, RedisEventLog
from api.jobs import chat_turn, export_to_chat, playwright_pdf, render_pdf
from api.live import RedisBroadcaster

logging.basicConfig(level=logging.INFO)


async def startup(ctx: dict[str, Any]) -> None:
    settings = Settings()
    engine, sessions = make_engine(settings.database_url)
    await create_schema(engine)
    tools = Tools()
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
        live=RedisBroadcaster(ctx["redis"]),
        channels=build_channels(settings),
        tools=tools,
        llm=llm,
        render_pdf=playwright_pdf,
    )


async def shutdown(ctx: dict[str, Any]) -> None:
    if "tools" in ctx:
        await ctx["tools"].aclose()
    if "engine" in ctx:
        await ctx["engine"].dispose()


load_dotenv(Path(__file__).resolve().parents[3] / ".env")  # repo-root .env in dev; real env vars win


class WorkerSettings:
    functions = [chat_turn, render_pdf, export_to_chat]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(Settings().redis_url)
    job_timeout = 600
    max_jobs = 4
    keep_result = 120

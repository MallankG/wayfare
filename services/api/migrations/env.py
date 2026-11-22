"""The API runs migrations on startup (api.db.migrate hands over a connection and holds the lock).
The CLI works too, against DATABASE_URL: `uv run alembic revision --autogenerate -m "add x"`."""

import asyncio
import os

from alembic import context

from api.db import Base, make_engine


def run(conn) -> None:  # type: ignore[no-untyped-def]
    context.configure(
        connection=conn,
        target_metadata=Base.metadata,
        render_as_batch=conn.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def from_env() -> None:
    engine, _ = make_engine(
        os.environ.get("DATABASE_URL", "postgresql+asyncpg://wayfare:wayfare@localhost:5432/wayfare")
    )
    async with engine.begin() as conn:
        await conn.run_sync(run)
    await engine.dispose()


if (conn := context.config.attributes.get("connection")) is not None:
    run(conn)
else:
    asyncio.run(from_env())

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from api.db import Base, make_engine, migrate


async def test_migrations_match_the_models(tmp_path):
    """A model change without a migration fails here: `uv run alembic revision --autogenerate -m "..."`."""
    engine, _ = make_engine(f"sqlite+aiosqlite:///{tmp_path}/m.db")
    await migrate(engine)
    await migrate(engine)  # idempotent: every API start runs it
    async with engine.connect() as conn:
        diff = await conn.run_sync(lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata))
    await engine.dispose()
    assert diff == []

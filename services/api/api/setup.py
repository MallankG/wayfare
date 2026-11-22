"""Set up and check a deployment's services: `uv run python -m api.setup` (reads .env / the environment).

Creates the database tables (migrations), the photo bucket, and checks Redis, storage signing and the LLM key,
so a wrong value shows up here instead of as a failed upload later."""

import asyncio
import os
import sys
from pathlib import Path

from agents.cli import load_dotenv


async def main() -> int:
    from redis.asyncio import Redis
    from sqlalchemy import text

    from api.db import Settings, make_engine, migrate
    from api.storage import Storage

    ok = True

    def report(name: str, good: bool, detail: str = "") -> None:
        nonlocal ok
        ok &= good
        print(f"{'✓' if good else '✗'} {name}{': ' + detail if detail else ''}")

    try:
        settings = Settings()
    except RuntimeError as e:
        report("settings", False, str(e))
        return 1
    engine, sessions = make_engine(settings.database_url)
    try:
        await migrate(engine)
        async with sessions() as s:
            version = (await s.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        report("database", True, f"migrated to {version}")
    except Exception as e:
        report("database", False, f"{type(e).__name__}: {e}")
    finally:
        await engine.dispose()

    storage = Storage()
    try:
        await storage.ensure_bucket()
        await storage.put("setup-check/hello.txt", b"wayfare", "text/plain")
        assert await storage.get("setup-check/hello.txt") == b"wayfare"
        link = storage.url("setup-check/hello.txt")
        await storage.delete("setup-check/hello.txt")
        report("storage", True, f"bucket {storage.bucket!r}: write, read, signed link ({link.split('?')[0]}…)")
    except Exception as e:
        report("storage", False, f"{type(e).__name__}: {e}")

    try:
        r = Redis.from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
        report("redis", True)
    except Exception as e:
        report("redis", False, f"{type(e).__name__}: {e}")

    report("llm key", bool(os.environ.get("GROQ_API_KEY")), "" if os.environ.get("GROQ_API_KEY") else "GROQ_API_KEY")
    report("contact", bool(os.environ.get("WAYFARE_CONTACT")), "WAYFARE_CONTACT (map services' usage policy)")
    report("web url", not settings.web_url.startswith("http://localhost"), settings.web_url)
    return 0 if ok else 1


if __name__ == "__main__":
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
    os.environ.setdefault("WAYFARE_ENV", "production")  # check exactly what production will see
    sys.exit(asyncio.run(main()))

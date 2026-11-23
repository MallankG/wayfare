"""Settings, tables and sessions. Generic SQLAlchemy types, so tests run on SQLite and production on Postgres."""

import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    URL,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    delete,
    func,
    inspect,
    make_url,
    select,
    text,
)
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import NullPool

log = logging.getLogger(__name__)


class Settings:
    def __init__(self) -> None:
        self.database_url = os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://wayfare:wayfare@localhost:5432/wayfare"
        )
        self.redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379")
        self.web_url = os.environ.get("WEB_URL", "http://localhost:3000").rstrip("/")
        self.telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.telegram_username = os.environ.get("TELEGRAM_BOT_USERNAME", "").lstrip("@")
        self.telegram_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
        self.discord_token = os.environ.get("DISCORD_BOT_TOKEN", "")
        self.discord_secret = os.environ.get("DISCORD_GATEWAY_SECRET", "")
        self.bluebubbles_url = os.environ.get("BLUEBUBBLES_URL", "").rstrip("/")
        self.bluebubbles_password = os.environ.get("BLUEBUBBLES_PASSWORD", "")
        self.imessage_secret = os.environ.get("IMESSAGE_WEBHOOK_SECRET", "")
        self.share_secret = os.environ.get("SHARE_SECRET", "")
        if not self.share_secret:
            if os.environ.get("WAYFARE_ENV", "production") != "dev":  # fail closed: a known secret forges share links
                raise RuntimeError("SHARE_SECRET must be set (or WAYFARE_ENV=dev for local development)")
            self.share_secret = "dev-only-share-secret"


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class Trip(Base):
    __tablename__ = "trips"
    __table_args__ = (UniqueConstraint("channel", "chat_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), default="New trip")
    channel: Mapped[str] = mapped_column(String(16), default="web")  # web | telegram | discord | imessage
    chat_id: Mapped[str | None] = mapped_column(String(200))  # the external conversation this trip lives in
    room_code: Mapped[str | None] = mapped_column(String(8), unique=True)  # web rooms: join code
    active_itinerary_id: Mapped[str | None] = mapped_column(String(32))
    voting_run_id: Mapped[str | None] = mapped_column(String(32))  # set while the group picks between variants
    notes: Mapped[str] = mapped_column(Text, default="")  # shared trip doc
    notes_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Member(Base):
    """A person in a trip: the organiser, a room guest, or a chat-app user. Web members hold a bearer token."""

    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("trip_id", "channel", "external_id"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    display_name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(16), default="member")  # organiser | member
    channel: Mapped[str] = mapped_column(String(16), default="web")
    external_id: Mapped[str | None] = mapped_column(String(200))  # chat-app user id
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)  # sha256 of the web token
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    author: Mapped[str] = mapped_column(String(80), default="")  # display name at send time
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    text: Mapped[str] = mapped_column(Text)
    blocks: Mapped[dict[str, Any]] = mapped_column(default=dict)  # quick_replies, itinerary ref, variants …
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Run(Base):
    __tablename__ = "plan_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | done | failed
    action: Mapped[str | None] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ItineraryRow(Base):
    __tablename__ = "itineraries"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), index=True)  # the run that created it
    label: Mapped[str] = mapped_column(String(80), default="Main")
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict[str, Any]]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ItineraryVersion(Base):
    __tablename__ = "itinerary_versions"
    itinerary_id: Mapped[str] = mapped_column(ForeignKey("itineraries.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict[str, Any]]
    op: Mapped[dict[str, Any]]
    author: Mapped[str] = mapped_column(String(16))  # user | agent
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Vote(Base):
    __tablename__ = "votes"
    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    itinerary_id: Mapped[str] = mapped_column(ForeignKey("itineraries.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Poll(Base):
    """A chat-app poll for picking a variant: maps the platform's poll id to the trip and variant order."""

    __tablename__ = "polls"
    channel: Mapped[str] = mapped_column(String(16), primary_key=True)
    poll_ref: Mapped[str] = mapped_column(String(200), primary_key=True)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(String(32))
    options: Mapped[list[Any]]  # itinerary ids in option order


class ProcessedEvent(Base):
    """Webhook idempotency: platforms retry deliveries."""

    __tablename__ = "processed_events"
    channel: Mapped[str] = mapped_column(String(16), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Photo(Base):
    """A scrapbook photo. Served only as re-encoded copies (EXIF stripped); its position is kept at place level."""

    __tablename__ = "photos"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    author: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default="processing")  # processing | ready | failed
    error: Mapped[str | None] = mapped_column(Text)
    original_key: Mapped[str] = mapped_column(String(200))
    display_key: Mapped[str | None] = mapped_column(String(200))
    thumb_key: Mapped[str | None] = mapped_column(String(200))
    taken_at: Mapped[datetime | None] = mapped_column(DateTime)  # camera-local time, as in EXIF
    lat: Mapped[float | None] = mapped_column()
    lng: Mapped[float | None] = mapped_column()
    place_id: Mapped[str | None] = mapped_column(String(64))
    place_name: Mapped[str | None] = mapped_column(String(200))
    slot_id: Mapped[str | None] = mapped_column(String(120))
    placed_by: Mapped[str] = mapped_column(String(16), default="none")  # match | exif | manual | none
    caption: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LandmarkModel(Base):
    """A 3D model for a place, from the OSM 3D Model Repository. source="none" caches a miss."""

    __tablename__ = "landmark_models"
    place_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(16))  # 3dmr | none
    model_id: Mapped[str | None] = mapped_column(String(40))
    storage_key: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200))
    lat: Mapped[float | None] = mapped_column()
    lng: Mapped[float | None] = mapped_column()
    attribution: Mapped[str | None] = mapped_column(String(300))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Export(Base):
    __tablename__ = "exports"
    itinerary_id: Mapped[str] = mapped_column(ForeignKey("itineraries.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)  # shortcut: in Postgres; move to R2 with the scrapbook (M4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Template(Base):
    """A ready-made itinerary in the feed (M6). Source of truth: api/feed/data/{slug}.json, synced on startup."""

    __tablename__ = "templates"
    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[Any]] = mapped_column(default=list)
    destinations: Mapped[list[Any]] = mapped_column(default=list)
    days: Mapped[int] = mapped_column(Integer)
    total_pp: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8))
    comfort: Mapped[str] = mapped_column(String(16))
    pace: Mapped[str] = mapped_column(String(16))
    cover_url: Mapped[str | None] = mapped_column(String(1000))
    data: Mapped[dict[str, Any]] = mapped_column()
    content_hash: Mapped[str] = mapped_column(String(64))
    uses: Mapped[int] = mapped_column(Integer, default=0)  # trips started from it: the feed's sort order
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class HttpCache(Base):
    """Cached open-data replies (OSM, routing, weather, FX), zlib-compressed. Lives in Postgres so the cache
    survives the free instance sleeping (its disk is wiped) and API and worker share it."""

    __tablename__ = "http_cache"
    k: Mapped[str] = mapped_column(String(64), primary_key=True)
    v: Mapped[bytes] = mapped_column(LargeBinary)
    exp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PgStore:
    """agents.tools.http.Store on Postgres. Never fails a plan: errors are a cache miss. Bounded: expired rows are
    pruned, and past HTTP_CACHE_MAX_ROWS the soonest-to-expire go (free Postgres is 0.5 GB)."""

    PRUNE_EVERY = 100

    def __init__(self, sessions: async_sessionmaker, max_rows: int | None = None) -> None:
        self.sessions = sessions
        self.max_rows = max_rows or int(os.environ.get("HTTP_CACHE_MAX_ROWS", "3000"))
        self._writes = 0

    async def get(self, key: str) -> bytes | None:
        try:
            async with self.sessions() as s:
                row = await s.get(HttpCache, key)
                if row is None:
                    return None
                exp = row.exp if row.exp.tzinfo else row.exp.replace(tzinfo=UTC)  # SQLite drops tz
                return row.v if exp > now() else None
        except Exception:
            log.warning("http cache read failed", exc_info=True)
            return None

    async def set(self, key: str, value: bytes, ttl: int) -> None:
        try:
            async with self.sessions() as s:
                await s.merge(HttpCache(k=key, v=value, exp=now() + timedelta(seconds=ttl)))
                self._writes += 1
                if self._writes % self.PRUNE_EVERY == 0:
                    await s.execute(delete(HttpCache).where(HttpCache.exp <= now()))
                    extra = (await s.scalar(select(func.count()).select_from(HttpCache)) or 0) - self.max_rows
                    if extra > 0:
                        oldest = select(HttpCache.k).order_by(HttpCache.exp).limit(extra)
                        await s.execute(delete(HttpCache).where(HttpCache.k.in_(oldest.scalar_subquery())))
                await s.commit()
        except Exception:  # e.g. two runs caching the same reply at once
            log.warning("http cache write failed", exc_info=True)


def database_url(url: str) -> URL:
    """Accept hosted Postgres URLs as given (Neon, Supabase, Render): postgres:// scheme, libpq-style SSL options."""
    u = make_url(url)
    if u.drivername in ("postgres", "postgresql"):
        u = u.set(drivername="postgresql+asyncpg")
    if u.drivername == "postgresql+asyncpg":
        q = dict(u.query)
        q.pop("channel_binding", None)  # libpq-only; asyncpg rejects it
        if "sslmode" in q:
            q["ssl"] = q.pop("sslmode")
        u = u.set(query=q)
    return u


def make_engine(url: str) -> tuple[AsyncEngine, async_sessionmaker]:
    # DB_POOL=off (the deploy image): no idle connections. They hold memory on a 512 MB host and keep a
    # scale-to-zero Postgres (Neon) awake, spending its free compute hours. Costs one connect per session.
    if os.environ.get("DB_POOL") == "off":
        engine = create_async_engine(database_url(url), poolclass=NullPool)
    else:  # small pool, recycled: hosted poolers (Supabase Supavisor) close idle clients
        engine = create_async_engine(
            database_url(url), pool_pre_ping=True, pool_size=3, max_overflow=5, pool_recycle=300
        )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def create_schema(engine: AsyncEngine) -> None:
    """Tests only: a fresh database straight from the models. Real databases go through migrate()."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


BASELINE = "0001"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
MIGRATION_LOCK = 0x57A7FA2E  # Postgres advisory lock id: one instance migrates at a time


async def migrate(engine: AsyncEngine) -> None:
    """Upgrade to the latest Alembic revision. A dev database made by create_all before M5 is stamped first."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI))

    def run(conn: Any) -> None:
        if conn.dialect.name == "postgresql":
            conn.execute(text(f"SELECT pg_advisory_xact_lock({MIGRATION_LOCK})"))
        cfg.attributes["connection"] = conn
        tables = inspect(conn)
        if tables.has_table("trips") and not tables.has_table("alembic_version"):
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")
        if conn.dialect.name == "postgresql":
            # Supabase serves every public table over its REST API to anyone with the project's anon key. Row-level
            # security with no policies closes that door; this app connects as the tables' owner, which RLS skips.
            for table in [*Base.metadata.tables, "alembic_version"]:
                conn.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))

    async with engine.begin() as conn:
        await conn.run_sync(run)

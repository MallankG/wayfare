"""Settings, tables and sessions. Generic SQLAlchemy types, so tests run on SQLite and production on Postgres."""

import os
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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


def make_engine(url: str) -> tuple[AsyncEngine, async_sessionmaker]:
    engine = create_async_engine(url, pool_pre_ping=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def create_schema(engine: AsyncEngine) -> None:
    # shortcut: create_all at startup. Switch to Alembic migrations before the first schema change after deploy (M5).
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

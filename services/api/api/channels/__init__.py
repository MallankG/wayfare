"""Chat-app channels. Each adapter turns platform payloads into ChatEvent / VoteEvent and sends replies back.

The agents never know which platform they're talking to; rich output degrades per platform (PRD §5.1, §6.5).
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ChatEvent:
    channel: str
    event_id: str  # platform-unique, for idempotency
    chat_id: str
    user_id: str
    user_name: str
    text: str
    addressed: bool  # mentioned / command / DM / button: Wayfare should answer
    command: str | None = None  # "plan", "newtrip", "export", "status", "help", "prefs", "refine"


@dataclass
class VoteEvent:
    channel: str
    event_id: str
    poll_ref: str
    user_id: str
    user_name: str
    option: int  # 0-based


@dataclass
class Outbound:
    text: str
    quick_replies: list[str] = field(default_factory=list)


class Adapter(Protocol):
    name: str

    async def send(self, chat_id: str, msg: Outbound) -> str | None: ...
    async def edit(self, chat_id: str, message_id: str, text: str) -> None: ...
    async def poll(self, chat_id: str, question: str, options: list[str]) -> str | None: ...
    async def send_document(self, chat_id: str, filename: str, data: bytes, caption: str) -> None: ...


COMMANDS = {"plan", "newtrip", "export", "status", "help", "prefs", "refine"}  # "vote" is internal (iMessage digits)

HELP = (
    "I'm Wayfare, your group's travel planner.\n"
    "• Mention me with where you'd like to go, your budget and what you love.\n"
    "• Everyone can add their preferences; say \"plan\" when you're ready and I'll suggest 2-3 options to vote on.\n"
    "• /status shows the current plan, /export sends a PDF, /newtrip starts over."
)


def parse_command(text: str, bot_username: str = "") -> tuple[str | None, str]:
    """'/plan@WayfareBot rest' -> ('plan', 'rest'). Unknown slash words are not commands."""
    t = text.strip()
    if not t.startswith("/"):
        return None, t
    head, _, rest = t[1:].partition(" ")
    name, _, target = head.partition("@")
    if target and bot_username and target.lower() != bot_username.lower():
        return None, t  # a command for another bot in the same group
    return (name.lower(), rest.strip()) if name.lower() in COMMANDS else (None, t)


def build_channels(settings: Any) -> dict[str, Any]:
    """Adapters for the chat apps that have credentials configured (api.db.Settings)."""
    from api.channels.discord import Discord
    from api.channels.imessage import IMessage
    from api.channels.telegram import Telegram

    out: dict[str, Any] = {}
    if settings.telegram_token:
        out["telegram"] = Telegram(settings.telegram_token, settings.telegram_username)
    if settings.discord_token:
        out["discord"] = Discord(settings.discord_token)
    if settings.bluebubbles_url and settings.bluebubbles_password:
        out["imessage"] = IMessage(settings.bluebubbles_url, settings.bluebubbles_password)
    return out

"""Chat apps: payload parsing for each platform and the full webhook → agent → reply → poll → vote loop."""

import contextlib

import httpx
from agents.concierge import ConciergeDecision
from agents.group import GroupPlan
from agents.schemas import DayPlanDraft
from test_api import concierge
from tests.fakes import FakeLLM
from tests.test_graph import sensible_plan
from tests.test_group import group_plan

from api.channels import Outbound, parse_command
from api.channels.discord import Discord
from api.channels.imessage import IMessage
from api.channels.telegram import Telegram


class Recorder:
    """A channel adapter that records what Wayfare would have sent."""

    def __init__(self, inner) -> None:
        self.inner, self.name = inner, inner.name
        self.sent: list[str] = []
        self.polls: list[list[str]] = []

    def parse(self, body):
        return self.inner.parse(body)

    async def send(self, chat_id: str, msg: Outbound) -> str:
        self.sent.append(msg.text)
        return str(len(self.sent))

    async def edit(self, chat_id: str, message_id: str, text: str) -> None:
        self.sent.append(f"(edit {message_id}) {text}")

    async def poll(self, chat_id: str, question: str, options: list[str]) -> str:
        self.polls.append(options)
        return "poll-1"

    async def send_document(self, chat_id: str, filename: str, data: bytes, caption: str) -> None:
        self.sent.append(f"[document {filename}]")


def tg_msg(uid: int, user: int, name: str, text: str, chat_type: str = "group") -> dict:
    return {
        "update_id": uid,
        "message": {
            "message_id": uid,
            "text": text,
            "chat": {"id": -100, "type": chat_type},
            "from": {"id": user, "first_name": name, "is_bot": False},
        },
    }


def test_parse_command():
    assert parse_command("/plan@WayfareBot now", "WayfareBot") == ("plan", "now")
    assert parse_command("/plan@OtherBot", "WayfareBot") == (None, "/plan@OtherBot")
    assert parse_command("/unknown hi") == (None, "/unknown hi")


def test_telegram_parse():
    tg = Telegram("t", "WayfareBot")
    ev = tg.parse(tg_msg(1, 7, "Alice", "@WayfareBot Lisbon in March"))
    assert ev.addressed and ev.text == "Lisbon in March" and ev.chat_id == "-100" and ev.user_name == "Alice"
    assert not tg.parse(tg_msg(2, 8, "Bob", "lol nice")).addressed  # group chatter
    assert tg.parse(tg_msg(3, 8, "Bob", "hi", chat_type="private")).addressed  # DMs are always for the bot
    vote = tg.parse(
        {"update_id": 4, "poll_answer": {"poll_id": "P", "user": {"id": 8, "first_name": "Bob"}, "option_ids": [2]}}
    )
    assert vote.poll_ref == "P" and vote.option == 2
    assert tg.parse({"update_id": 5, "poll_answer": {"poll_id": "P", "user": {"id": 8}, "option_ids": []}}) is None


def test_discord_and_imessage_parse():
    dc = Discord("t")
    ev = dc.parse(
        {
            "kind": "message",
            "message_id": 1,
            "channel_id": 9,
            "author_id": 2,
            "author_name": "Chen",
            "content": "/plan",
            "mentioned": False,
        }
    )
    assert ev.command == "plan" and ev.addressed
    assert dc.parse({"kind": "vote", "message_id": 5, "user_id": 2, "answer_id": 1}).option == 0
    im = IMessage("http://mac", "pw")
    group = {
        "type": "new-message",
        "data": {
            "guid": "g1",
            "text": "2",
            "isFromMe": False,
            "handle": {"address": "+1555"},
            "chats": [{"guid": "iMessage;+;chat1"}],
        },
    }
    assert im.parse(group).command == "vote"
    group["data"]["text"] = "sounds fun"
    assert not im.parse(group).addressed
    group["data"]["isFromMe"] = True
    assert im.parse(group) is None


async def test_telegram_group_flow_end_to_end(harness):
    rec = Recorder(Telegram("t", "WayfareBot"))
    harness.deps["channels"] = {"telegram": rec}
    harness.deps["settings"].telegram_secret = "s3cret"
    hook = {"X-Telegram-Bot-Api-Secret-Token": "s3cret"}
    assert (await harness.client.post("/webhooks/telegram", json=tg_msg(1, 7, "Alice", "hi"))).status_code == 401

    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("answer")})
    await harness.client.post("/webhooks/telegram", headers=hook, json=tg_msg(1, 8, "Bob", "chatter"))
    await harness.client.post(
        "/webhooks/telegram", headers=hook, json=tg_msg(2, 7, "Alice", "@WayfareBot Lisbon, €900 each")
    )
    await harness.client.post("/webhooks/telegram", headers=hook, json=tg_msg(2, 7, "Alice", "dup"))  # a retry
    await harness.drain()
    await harness.client.post(
        "/webhooks/telegram", headers=hook, json=tg_msg(3, 8, "Bob", "@WayfareBot I'm in, veggie")
    )
    await harness.drain()
    assert rec.sent[:2] == ["[answer]", "[answer]"]

    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("plan"), GroupPlan: lambda _: group_plan(), DayPlanDraft: sensible_plan}
    )
    await harness.client.post("/webhooks/telegram", headers=hook, json=tg_msg(4, 7, "Alice", "/plan@WayfareBot"))
    await harness.drain()
    assert rec.polls == [["1. Budget-smart", "2. Balanced", "3. Balanced+"]]
    assert any(t.startswith("Here are 3 options") and "/share/" in t for t in rec.sent)
    assert any(t.startswith("(edit") and "⏳" in t for t in rec.sent)  # progress edits one status message

    for uid, user in ((5, 7), (6, 8)):
        await harness.client.post(
            "/webhooks/telegram",
            headers=hook,
            json={
                "update_id": uid,
                "poll_answer": {"poll_id": "poll-1", "user": {"id": user, "first_name": "x"}, "option_ids": [1]},
            },
        )
    assert "We're going with Balanced" in rec.sent[-1]

    await harness.client.post("/webhooks/telegram", headers=hook, json=tg_msg(7, 8, "Bob", "/export"))
    await harness.drain()
    assert rec.sent[-1].startswith("[document wayfare-")


async def test_imessage_numbered_votes(harness):
    rec = Recorder(IMessage("http://mac", "pw"))
    rec.poll = lambda chat, q, opts: _text_poll(rec, chat, opts)  # type: ignore[method-assign]
    harness.deps["channels"] = {"imessage": rec}
    harness.deps["settings"].imessage_secret = "abc"

    def msg(guid: str, who: str, text: str) -> dict:
        return {
            "type": "new-message",
            "data": {
                "guid": guid,
                "text": text,
                "isFromMe": False,
                "handle": {"address": who},
                "chats": [{"guid": "iMessage;+;chat1"}],
            },
        }

    harness.deps["llm"] = FakeLLM({ConciergeDecision: concierge("answer")})
    await harness.client.post("/webhooks/imessage/abc", json=msg("a", "+1", "wayfare: Lisbon please"))
    await harness.drain()
    await harness.client.post("/webhooks/imessage/abc", json=msg("b", "+2", "wayfare count me in"))
    await harness.drain()
    harness.deps["llm"] = FakeLLM(
        {ConciergeDecision: concierge("plan"), GroupPlan: lambda _: group_plan(), DayPlanDraft: sensible_plan}
    )
    await harness.client.post("/webhooks/imessage/abc", json=msg("c", "+1", "/plan"))
    await harness.drain()
    assert (await harness.client.post("/webhooks/imessage/wrong", json=msg("x", "+1", "1"))).status_code == 401
    await harness.client.post("/webhooks/imessage/abc", json=msg("d", "+1", "3"))
    await harness.client.post("/webhooks/imessage/abc", json=msg("e", "+2", "3"))
    assert "We're going with Balanced+" in rec.sent[-1]


async def _text_poll(rec: Recorder, chat: str, opts: list[str]) -> str:
    rec.polls.append(opts)
    return f"text:{chat}"


async def test_adapters_send_the_right_requests():
    calls: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        if "telegram" in req.url.host:
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 5, "poll": {"id": "PX"}}})
        if "discord" in req.url.host:
            return httpx.Response(200, json={"id": "777"})
        return httpx.Response(200, json={"data": {"guid": "G"}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tg, dc, im = Telegram("TOKEN", "WayfareBot", client), Discord("TOKEN", client), IMessage("http://mac", "pw", client)
    assert await tg.send("1", Outbound("hi", ["Yes"])) == "5" and await tg.poll("1", "Q?", ["a", "b"]) == "PX"
    assert await dc.poll("9", "Q?", ["a", "b"]) == "777" and await im.send("c", Outbound("hi")) == "G"
    assert calls[0].url.path.endswith("/sendMessage") and b"inline_keyboard" in calls[0].content
    assert calls[2].headers["Authorization"] == "Bot TOKEN" and b'"poll"' in calls[2].content
    assert calls[3].url.params["password"] == "pw"


def test_review_fixes_in_parsing():
    from api.channels.telegram import _utf8_cut

    assert parse_command("/vote balanced") == (None, "/vote balanced")  # not a user command any more
    cut = _utf8_cut("Ir a São Jorge e Alfama 🏰🏰🏰🏰🏰🏰🏰🏰🏰🏰🏰", 64)
    assert len(cut.encode()) <= 64 and cut.startswith("Ir a São Jorge")


async def test_empty_events_are_ignored_and_failures_can_be_retried(harness):
    from sqlalchemy import select

    from api.db import Message, ProcessedEvent
    from api.trips import ingest

    rec = Recorder(Discord("t"))
    harness.deps["channels"] = {"discord": rec}
    empty = rec.parse({"kind": "message", "message_id": 1, "channel_id": 9, "author_id": 2, "content": ""})
    await ingest(harness.deps, empty)
    async with harness.deps["sessions"]() as s:
        assert (await s.execute(select(Message))).first() is None

    harness.deps["queue"].enqueue = _boom  # type: ignore[method-assign]
    ev = rec.parse({"kind": "message", "message_id": 2, "channel_id": 9, "author_id": 2, "content": "/export"})
    with contextlib.suppress(RuntimeError):
        await ingest(harness.deps, ev)
    async with harness.deps["sessions"]() as s:
        assert await s.get(ProcessedEvent, ("discord", "2")) is None  # released: the platform's retry will work


async def _boom(*_a, **_k):
    raise RuntimeError("queue down")

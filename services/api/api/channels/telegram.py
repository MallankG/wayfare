"""Telegram Bot API. Webhook updates in; sendMessage / editMessageText / sendPoll / sendDocument out.

Group privacy mode stays on, so the bot only receives commands, @mentions and replies to it (PRD §6.5).
"""

import contextlib
from typing import Any

import httpx

from api.channels import ChatEvent, Outbound, VoteEvent, capped_download, parse_command


class Telegram:
    name = "telegram"

    def __init__(self, token: str, username: str, client: httpx.AsyncClient | None = None) -> None:
        self.base = f"https://api.telegram.org/bot{token}"
        self.username = username
        self.client = client or httpx.AsyncClient(timeout=20)

    # ---- inbound
    def parse(self, update: dict[str, Any]) -> ChatEvent | VoteEvent | None:
        uid = str(update.get("update_id", ""))
        if pa := update.get("poll_answer"):
            user = pa.get("user") or {}
            if not pa.get("option_ids"):
                return None  # a retracted vote
            return VoteEvent("telegram", uid, str(pa["poll_id"]), str(user.get("id")), _name(user), pa["option_ids"][0])
        if cq := update.get("callback_query"):  # a tapped quick-reply button acts like a message
            msg = cq.get("message") or {}
            return ChatEvent(
                "telegram",
                uid,
                str(msg.get("chat", {}).get("id")),
                str(cq["from"]["id"]),
                _name(cq["from"]),
                cq.get("data", ""),
                addressed=True,
            )
        msg = update.get("message")
        if not msg or msg.get("from", {}).get("is_bot") or not ("text" in msg or "photo" in msg):
            return None
        chat = msg["chat"]
        text = msg.get("text") or msg.get("caption") or ""
        photos = [max(msg["photo"], key=lambda p: p.get("file_size", 0))["file_id"]] if msg.get("photo") else []
        command, rest = parse_command(text, self.username)
        mention = f"@{self.username}".lower()
        replied_to_bot = (msg.get("reply_to_message") or {}).get("from", {}).get(
            "username", ""
        ).lower() == self.username.lower()
        addressed = chat.get("type") == "private" or command is not None or mention in text.lower() or replied_to_bot
        clean = rest if command else text.replace(f"@{self.username}", "").strip()
        return ChatEvent(
            "telegram",
            uid,
            str(chat["id"]),
            str(msg["from"]["id"]),
            _name(msg["from"]),
            clean,
            addressed=addressed,
            command=command,
            photos=photos,
        )

    # ---- outbound
    async def _call(self, method: str, **kw: Any) -> dict:
        r = await self.client.post(f"{self.base}/{method}", **kw)
        r.raise_for_status()
        return r.json().get("result") or {}

    async def send(self, chat_id: str, msg: Outbound) -> str | None:
        body: dict[str, Any] = {"chat_id": chat_id, "text": msg.text[:4096]}
        if msg.quick_replies:
            body["reply_markup"] = {
                "inline_keyboard": [[{"text": q[:40], "callback_data": _utf8_cut(q, 64)}] for q in msg.quick_replies]
            }
        res = await self._call("sendMessage", json=body)
        return str(res.get("message_id")) if res else None

    async def fetch_photo(self, ref: str) -> bytes:
        path = (await self._call("getFile", json={"file_id": ref})).get("file_path")
        if not path:
            raise ValueError("telegram returned no file path")
        return await capped_download(self.client, f"{self.base.replace('/bot', '/file/bot')}/{path}")

    async def answer_callback(self, query_id: str) -> None:
        with contextlib.suppress(httpx.HTTPError):  # cosmetic only
            await self._call("answerCallbackQuery", json={"callback_query_id": query_id})

    async def edit(self, chat_id: str, message_id: str, text: str) -> None:
        await self._call(
            "editMessageText", json={"chat_id": chat_id, "message_id": int(message_id), "text": text[:4096]}
        )

    async def poll(self, chat_id: str, question: str, options: list[str]) -> str | None:
        res = await self._call(
            "sendPoll",
            json={
                "chat_id": chat_id,
                "question": question[:300],
                "is_anonymous": False,
                "options": [{"text": o[:100]} for o in options],
            },
        )
        return str(res.get("poll", {}).get("id")) if res else None

    async def send_document(self, chat_id: str, filename: str, data: bytes, caption: str) -> None:
        await self._call(
            "sendDocument",
            data={"chat_id": chat_id, "caption": caption[:1024]},
            files={"document": (filename, data, "application/pdf")},
        )


def _utf8_cut(text: str, limit: int) -> str:
    """Telegram limits callback_data to 64 bytes, not characters: accents and emoji take several bytes."""
    return text.encode()[:limit].decode(errors="ignore")


def _name(user: dict) -> str:
    return (user.get("first_name") or user.get("username") or "Someone")[:80]

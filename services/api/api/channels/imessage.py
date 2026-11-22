"""iMessage through a self-hosted BlueBubbles server (an always-on Mac). No official Apple bot API exists.

Inbound: BlueBubbles "new-message" webhooks. Outbound: its REST API. iMessage has no polls or edits, so votes are
numbered replies and progress updates are skipped (PRD §6.5).
"""

import re
import uuid
from typing import Any

import httpx

from api.channels import ChatEvent, Outbound, capped_download, parse_command


class IMessage:
    name = "imessage"

    def __init__(self, server: str, password: str, client: httpx.AsyncClient | None = None) -> None:
        self.server, self.password = server, password
        self.client = client or httpx.AsyncClient(timeout=30)

    def parse(self, body: dict[str, Any]) -> ChatEvent | None:
        if body.get("type") != "new-message":
            return None
        d = body.get("data") or {}
        photos = [a["guid"] for a in d.get("attachments") or [] if str(a.get("mimeType", "")).startswith("image/")]
        if d.get("isFromMe") or not d.get("chats") or not (d.get("text") or photos):
            return None
        chat = d["chats"][0]
        group = ";+;" in chat.get("guid", "")  # "iMessage;+;chat…" is a group, "iMessage;-;+1555…" a DM
        text = (d.get("text") or "").strip()
        command, rest = parse_command(text)
        handle = (d.get("handle") or {}).get("address", "unknown")
        is_vote = bool(re.fullmatch(r"[1-3]", text))
        addressed = not group or command is not None or "wayfare" in text.lower() or is_vote
        if group and not addressed:
            photos = []  # never import a group's photos unless someone sends them to Wayfare
        return ChatEvent(
            "imessage",
            d.get("guid", str(uuid.uuid4())),
            chat["guid"],
            handle,
            (d.get("handle") or {}).get("displayName") or handle,
            rest if command else text,
            addressed=addressed,
            command="vote" if is_vote else command,
            photos=photos,
        )

    async def fetch_photo(self, ref: str) -> bytes:
        return await capped_download(
            self.client, f"{self.server}/api/v1/attachment/{ref}/download", params={"password": self.password}
        )

    async def _post(self, path: str, **kw: Any) -> dict:
        r = await self.client.post(f"{self.server}/api/v1{path}", params={"password": self.password}, **kw)
        r.raise_for_status()
        return r.json().get("data") or {}

    async def send(self, chat_id: str, msg: Outbound) -> str | None:
        text = msg.text + ("\n" + "\n".join(f"• {q}" for q in msg.quick_replies) if msg.quick_replies else "")
        res = await self._post(
            "/message/text", json={"chatGuid": chat_id, "tempGuid": str(uuid.uuid4()), "message": text}
        )
        return res.get("guid")

    async def edit(self, chat_id: str, message_id: str, text: str) -> None:
        return None  # not supported; callers only edit progress messages

    async def poll(self, chat_id: str, question: str, options: list[str]) -> str | None:
        lines = "\n".join(f"{i + 1}. {o}" for i, o in enumerate(options))
        await self.send(chat_id, Outbound(f"{question}\n{lines}\nReply 1, 2 or 3 to vote."))
        return f"text:{chat_id}"  # votes arrive as numbered replies in this chat

    async def send_document(self, chat_id: str, filename: str, data: bytes, caption: str) -> None:
        await self._post(
            "/message/attachment",
            data={"chatGuid": chat_id, "tempGuid": str(uuid.uuid4()), "name": filename},
            files={"attachment": (filename, data, "application/pdf")},
        )
        if caption:
            await self.send(chat_id, Outbound(caption))

"""Discord. Inbound events come from the gateway service (services/discord_gateway), already normalised to JSON;
outbound uses the REST API: messages, edits, native polls and file uploads."""

import json
from typing import Any
from urllib.parse import urlparse

import httpx

from api.channels import ChatEvent, Outbound, VoteEvent, capped_download, parse_command

API = "https://discord.com/api/v10"
DISCORD_CDN = {"cdn.discordapp.com", "media.discordapp.net"}


class Discord:
    name = "discord"

    def __init__(self, token: str, client: httpx.AsyncClient | None = None) -> None:
        self.headers = {"Authorization": f"Bot {token}"}
        self.client = client or httpx.AsyncClient(timeout=20)

    def parse(self, body: dict[str, Any]) -> ChatEvent | VoteEvent | None:
        """`body` is what the gateway forwards: {"kind": "message" | "vote", ...}."""
        if body.get("kind") == "vote":
            return VoteEvent(
                "discord",
                f"vote:{body['message_id']}:{body['user_id']}:{body['answer_id']}",
                str(body["message_id"]),
                str(body["user_id"]),
                body.get("user_name", "Someone"),
                int(body["answer_id"]) - 1,
            )  # Discord answer ids start at 1
        if body.get("kind") != "message" or body.get("author_is_bot"):
            return None
        command, rest = parse_command(body.get("content", ""))
        return ChatEvent(
            "discord",
            str(body["message_id"]),
            str(body["channel_id"]),
            str(body["author_id"]),
            body.get("author_name", "Someone")[:80],
            rest if command else body.get("content", ""),
            addressed=bool(body.get("mentioned") or body.get("is_dm") or command),
            command=command,
            photos=[
                a["url"] for a in body.get("attachments", []) if str(a.get("content_type", "")).startswith("image/")
            ],
        )

    async def fetch_photo(self, ref: str) -> bytes:
        if urlparse(ref).hostname not in DISCORD_CDN:
            raise ValueError("not a Discord attachment URL")
        return await capped_download(self.client, ref)

    async def _req(self, method: str, path: str, **kw: Any) -> dict:
        r = await self.client.request(method, f"{API}{path}", headers=self.headers, **kw)
        r.raise_for_status()
        return r.json() if r.content else {}

    async def send(self, chat_id: str, msg: Outbound) -> str | None:
        text = msg.text
        if msg.quick_replies:  # no interaction endpoint: suggestions become text the user can copy
            text += "\n" + " · ".join(f"`{q}`" for q in msg.quick_replies)
        res = await self._req("POST", f"/channels/{chat_id}/messages", json={"content": text[:2000]})
        return str(res.get("id")) if res else None

    async def edit(self, chat_id: str, message_id: str, text: str) -> None:
        await self._req("PATCH", f"/channels/{chat_id}/messages/{message_id}", json={"content": text[:2000]})

    async def poll(self, chat_id: str, question: str, options: list[str]) -> str | None:
        body = {
            "poll": {
                "question": {"text": question[:300]},
                "duration": 24,
                "allow_multiselect": False,
                "answers": [{"poll_media": {"text": o[:55]}} for o in options],
            }
        }
        res = await self._req("POST", f"/channels/{chat_id}/messages", json=body)
        return str(res.get("id")) if res else None

    async def send_document(self, chat_id: str, filename: str, data: bytes, caption: str) -> None:
        await self._req(
            "POST",
            f"/channels/{chat_id}/messages",
            data={"payload_json": json.dumps({"content": caption[:2000]})},
            files={"files[0]": (filename, data, "application/pdf")},
        )

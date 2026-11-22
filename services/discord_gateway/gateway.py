"""Discord gateway relay: `uv run python gateway.py`.

Discord delivers messages over a websocket, not webhooks, so this small process keeps that connection (it needs one
always-on instance) and forwards normalised events to the API. Without the privileged Message Content intent,
Discord still sends the text of messages that @mention the bot and of DMs, which is all Wayfare needs.
"""

import logging
import os

import discord
import httpx

API = os.environ.get("WAYFARE_API_URL", "http://localhost:8000").rstrip("/")
SECRET = os.environ["DISCORD_GATEWAY_SECRET"]
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("gateway")

intents = discord.Intents.default()
intents.polls = True
client = discord.Client(intents=intents)
http = httpx.AsyncClient(timeout=15, headers={"X-Wayfare-Gateway-Secret": SECRET})


async def forward(body: dict) -> None:
    try:
        (await http.post(f"{API}/webhooks/discord", json=body)).raise_for_status()
    except httpx.HTTPError:
        log.exception("relay failed")  # the API is idempotent on message ids, so a manual replay is safe


@client.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or client.user is None:
        return
    mentioned = client.user in message.mentions
    is_dm = isinstance(message.channel, discord.DMChannel)
    if not (mentioned or is_dm):
        return  # without the Message Content intent other messages arrive empty anyway; don't relay chatter
    content = message.content.replace(f"<@{client.user.id}>", "").strip()
    await forward(
        {
            "kind": "message",
            "message_id": message.id,
            "channel_id": message.channel.id,
            "author_id": message.author.id,
            "author_name": message.author.display_name,
            "content": content,
            "mentioned": mentioned,
            "is_dm": is_dm,
            "attachments": [{"url": a.url, "content_type": a.content_type} for a in message.attachments],
        }
    )


@client.event
async def on_raw_poll_vote_add(payload: discord.RawPollVoteActionEvent) -> None:
    user = client.get_user(payload.user_id)
    await forward(
        {
            "kind": "vote",
            "message_id": payload.message_id,
            "user_id": payload.user_id,
            "user_name": user.display_name if user else "Someone",
            "answer_id": payload.answer_id,
        }
    )


if __name__ == "__main__":
    client.run(os.environ["DISCORD_BOT_TOKEN"])

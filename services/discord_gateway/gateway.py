"""Discord gateway relay: `uv run python gateway.py`.

Discord delivers messages over a websocket, not webhooks, so this small process keeps that connection (it needs one
always-on instance) and forwards normalised events to the API. Without the privileged Message Content intent,
Discord still sends the text of messages that @mention the bot and of DMs, which is all Wayfare needs.

It also registers Wayfare's slash commands (/plan, /status, /export, /newtrip, /help). A slash command reaches the
API as the same "/plan …" text a mention would, so there's one command path for every channel.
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
tree = discord.app_commands.CommandTree(client)
SLASH = {
    "plan": "Plan 2-3 options for the group to vote on",
    "status": "Show the current plan",
    "export": "Get the current plan as a PDF",
    "newtrip": "Start a new trip in this chat",
    "help": "What Wayfare can do",
}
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


def slash(name: str, description: str) -> None:
    @tree.command(name=name, description=description)
    @discord.app_commands.describe(details="Optional: anything to add, e.g. '4 days in Rome, mid budget'")
    async def command(interaction: discord.Interaction, details: str | None = None) -> None:
        # Discord needs an answer within 3 s; Wayfare's real reply comes as a normal message from the API
        await interaction.response.send_message("On it ✨" if name in ("plan", "export") else "👍", silent=True)
        await forward(
            {
                "kind": "message",
                "message_id": interaction.id,  # unique per use: the API's idempotency key
                "channel_id": interaction.channel_id,
                "author_id": interaction.user.id,
                "author_name": interaction.user.display_name,
                "content": f"/{name} {details or ''}".strip(),
                "mentioned": True,
                "is_dm": interaction.guild is None,
                "attachments": [],
            }
        )


for _name, _description in SLASH.items():
    slash(_name, _description)


_synced = False


@client.event
async def on_ready() -> None:
    """on_ready fires again after every reconnect; Discord rate-limits command updates, so sync once per process."""
    global _synced
    if _synced:
        return
    _synced = True
    synced = await tree.sync()  # global commands; Discord can take a while to show new ones everywhere
    log.info("slash commands registered: %s", ", ".join(c.name for c in synced))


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

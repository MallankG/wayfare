# Wayfare

Multi-agent travel planner you chat with: on the web, or by adding it to a **Telegram, Discord or iMessage** group chat. Everyone drops their budget and vibe; specialist agents (transport, lodging, day planner, scheduler, validator) build timed, budget-checked, day-by-day itineraries, and the group votes on 2–3 variants.

- **Canvas:** the itinerary sits beside the chat, Claude-style, and the group edits it in place.
- **Day maps:** every day's stops and route, with walk / transit / taxi legs picked to fit the budget.
- **Rooms:** create a web room, share the code, plan together live.
- **3D scrapbook:** trip photos pinned on a 3D OpenStreetMap map, with landmarks like the Taj Mahal as real 3D models.
- **PDF export** of any itinerary, trip doc or scrapbook.

**Stack:** Next.js · FastAPI · LangGraph · Groq (open-weight `gpt-oss` models) · Postgres · Redis · Duffel · LiteAPI · MapLibre + OpenStreetMap (3D)

- [Product requirements](docs/PRD.md)
- [System architecture & diagrams](docs/ARCHITECTURE.md)


## Run it locally

```bash
cp .env.example .env              # GROQ_API_KEY for chat; WAYFARE_CONTACT for OSM services
docker compose up -d              # Postgres + Redis
cd services/api && uv sync && uv run playwright install chromium
uv run uvicorn api.main:app --port 8000        # API
uv run arq api.worker.WorkerSettings           # worker (another terminal): chat turns, PDF export
cd apps/web && pnpm install && pnpm dev        # web app on http://localhost:3000
```

No LLM key yet? `uv run python -m api.seed itinerary.json` (in `services/api`) loads a saved itinerary and prints a
workspace link, so the canvas, maps and PDF export can be tried without chat. Add `--room` for a two-person room
voting on three variants.

Chat apps: fill the Telegram / Discord / BlueBubbles settings in `.env`. On Discord, mention the bot to use
commands ("@Wayfare /status"); native slash commands aren't registered yet. Discord also needs the relay:
`cd services/discord_gateway && uv run python gateway.py`.

Planner only, from the terminal: `cd services/agents && uv run python -m agents.cli "4 days in Lisbon, mid budget"`.

Checks: `uv run pytest` in `services/agents` and `services/api` (offline, no keys) · `pnpm lint && pnpm build` in
`apps/web` · live evals: `uv run python ../../evals/run.py` from `services/agents`.

## Status

- [x] **M1 Core planner**: LangGraph agents on open data (OSM, Valhalla, Transitous, Wikidata, Open-Meteo), Duffel/LiteAPI with estimate fallbacks, deterministic scheduler + validator with a fix loop, CLI, evals
- [x] **M2 API + web**: FastAPI + Postgres + arq worker, SSE progress, Concierge chat (ask / answer / plan / refine), Claude-style canvas with versioned patch ops and undo, day route maps in 2D/3D (MapLibre + OpenStreetMap), share links, PDF export
- [x] **M3 Groups**: web rooms (join by code, live chat, presence, typing, shared notes), group aggregator with hard-constraint merge and parallel variant planning (LangGraph `Send`), voting (majority wins, organiser can pick), Telegram / Discord / iMessage adapters with polls, progress edits and `/export` PDFs
- [ ] M4 3D scrapbook
- [ ] M5 Hardening + deploy

# Wayfare

Multi-agent travel planner you chat with: on the web, or by adding it to a **Telegram, Discord or iMessage** group chat. Everyone drops their budget and vibe; specialist agents (transport, lodging, day planner, scheduler, validator) build timed, budget-checked, day-by-day itineraries, and the group votes on 2–3 variants.

- **Canvas:** the itinerary sits beside the chat, Claude-style, and the group edits it in place.
- **Day maps:** every day's stops and route, with walk / transit / taxi legs picked to fit the budget.
- **Rooms:** create a web room, share the code, plan together live.
- **3D scrapbook:** trip photos pinned on a 3D OpenStreetMap map, with landmarks like the Taj Mahal as real 3D models.
- **PDF export** of any itinerary, trip doc or scrapbook.
- **Ready-made trips:** a feed of hour-by-hour plans for popular trips. Use one as it is, or copy it onto your dates and change anything.

**Stack:** Next.js · FastAPI · LangGraph · Groq (open-weight `gpt-oss` models) · Postgres · Redis · Duffel · LiteAPI · MapLibre + OpenStreetMap (3D)

- [Product requirements](docs/PRD.md)
- [System architecture & diagrams](docs/ARCHITECTURE.md)
- [Deployment guide (free tier)](docs/DEPLOYMENT.md)
- [Write-up: running in 512 MB, the memory management system](docs/BLOG.md)
- [Interview questions & answers](docs/INTERVIEW_QUESTIONS.md)
- [API reference for the frontend](docs/API.md) · [OpenAPI schema](docs/openapi.json)


## Run it locally

```bash
cp .env.example .env              # GROQ_API_KEY for chat; WAYFARE_CONTACT for OSM services
docker compose up -d              # Postgres, Redis, SeaweedFS (S3-compatible photo storage)
cd services/api && uv sync && uv run playwright install chromium
uv run uvicorn api.main:app --port 8000        # API
uv run arq api.worker.WorkerSettings           # worker (another terminal): chat turns, PDF export
cd apps/web && pnpm install && pnpm dev        # web app on http://localhost:3000
```

No LLM key yet? `uv run python -m api.seed itinerary.json` (in `services/api`) loads a saved itinerary and prints a
workspace link, so the canvas, maps and PDF export can be tried without chat. Add `--room` for a two-person room
voting on three variants.

Chat apps: fill the Telegram / Discord / BlueBubbles settings in `.env`. On Discord, use the slash commands
(/plan, /status, /export, /newtrip, /help) or mention the bot. Discord also needs the relay:
`cd services/discord_gateway && uv run python gateway.py`.

Ready-made trips: `uv run python -m api.feed generate` (in `services/api`, needs `GROQ_API_KEY`) plans every trip
in `api/feed/popular.yaml` and writes `api/feed/data/*.json`; commit them to publish. `python -m api.feed publish
TRIP_ID SLUG` turns an existing trip into a template.

Planner only, from the terminal: `cd services/agents && uv run python -m agents.cli "4 days in Lisbon, mid budget"`.

Checks: `uv run pytest` in `services/agents` and `services/api` (offline, no keys) · `pnpm lint && pnpm build` in
`apps/web` · live evals: `uv run python ../../evals/run.py` from `services/agents`.

## Status

- [x] **M1 Core planner**: LangGraph agents on open data (OSM, Valhalla, Transitous, Wikidata, Open-Meteo), Duffel/LiteAPI with estimate fallbacks, deterministic scheduler + validator with a fix loop, CLI, evals
- [x] **M2 API + web**: FastAPI + Postgres + arq worker, SSE progress, Concierge chat (ask / answer / plan / refine), Claude-style canvas with versioned patch ops and undo, day route maps in 2D/3D (MapLibre + OpenStreetMap), share links, PDF export
- [x] **M3 Groups**: web rooms (join by code, live chat, presence, typing, shared notes), group aggregator with hard-constraint merge and parallel variant planning (LangGraph `Send`), voting (majority wins, organiser can pick), Telegram / Discord / iMessage adapters with polls, progress edits and `/export` PDFs
- [x] **M4 3D scrapbook**: photo uploads (web and chat apps), EXIF location/time, EXIF-free copies, auto-matching to the stop each photo was taken at, a 3D OpenStreetMap map with terrain and openly licensed landmark models (3dmr.eu), gallery popups, manual pinning, trip replay, scrapbook PDF
- [x] **M5 Hardening + deploy**: Alembic migrations (run on startup, locked), Redis rate limits on every costly route, friendly LLM-quota errors, Langfuse tracing, a single 512 MB container (API + in-process worker + Discord relay), Render Blueprint, weekly live evals and an image build in CI
- [x] **M6 Ready-made trips feed**: templates as content in git (synced on startup), public cached feed with search and tags, a detail page with the full plan, "use this plan" (solo or room) that copies it onto your dates (weekday-aligned, re-checked), a generator that plans popular trips with the real agents
- [x] **Backend complete**: room controls (lock, remove members, 30-day code expiry), PDFs in object storage, presence heartbeats, Concierge tracing, a "my trips" endpoint for dashboards, Discord slash commands, API reference + OpenAPI schema
- [x] **Frontend F1**: "Your trips" dashboard on the home page (from the keys this browser holds), a room panel (invite link + QR code, people with presence, organiser lock / new code / remove), clear messages for expired codes, locked rooms and removed members

## Runs on free services only

| Need | Service | Free tier |
|---|---|---|
| LLM | Groq (`gpt-oss-120b`, `gpt-oss-20b`) | Free tier, rate-limited |
| Maps, places, geocoding | OpenStreetMap: OpenFreeMap tiles, Overpass, Photon, Wikidata | Free public services (fair use) |
| Routing / transit | Valhalla (FOSSGIS), Transitous | Free (Transitous: open-source, non-commercial) |
| Terrain / 3D models | Mapterhorn DEM, OSM 3D Model Repository | Free |
| Weather / FX | Open-Meteo, Frankfurter | Free |
| Flights / hotels (optional) | Duffel test mode, LiteAPI sandbox; estimates otherwise | Free |
| Photo storage | SeaweedFS locally; Supabase Storage via the S3 API | 1 GB, 5 GB egress/month |
| Chat apps | Telegram, Discord bots; BlueBubbles (self-hosted on a Mac) | Free |
| API + worker | Northflank Sandbox (2 always-on services); fallback: Render free web service | up to $20/month of resources / 512 MB |
| Queue / pub-sub | Northflank Redis add-on (Render: Key Value) | no command cap |
| Database | Supabase Postgres (session pooler) | 500 MB; paused after 7 idle days (a workflow pings it) |
| Web app | Vercel Hobby | Free for non-commercial use |
| Tracing (optional) | Langfuse Cloud Hobby | 50k units/month |
| CI | GitHub Actions | 2,000 min/month on private repos |

## Deploy for free

Step by step, with every account and key: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). In short: Supabase (Postgres +
photo storage), Northflank (API service, worker service, Redis add-on; Render as a no-card fallback), Vercel
(`apps/web`). `cd services/api && uv run python -m api.setup` migrates the database, creates the bucket and checks
every connection before you deploy.


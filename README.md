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
- [Write-up: a multi-agent planner in 512 MB on free tiers](docs/BLOG.md)
- [Interview questions & answers](docs/INTERVIEW_QUESTIONS.md)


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
- [x] **M4 3D scrapbook**: photo uploads (web and chat apps), EXIF location/time, EXIF-free copies, auto-matching to the stop each photo was taken at, a 3D OpenStreetMap map with terrain and openly licensed landmark models (3dmr.eu), gallery popups, manual pinning, trip replay, scrapbook PDF
- [x] **M5 Hardening + deploy**: Alembic migrations (run on startup, locked), Redis rate limits on every costly route, friendly LLM-quota errors, Langfuse tracing, a single 512 MB container (API + in-process worker + Discord relay), Render Blueprint, weekly live evals and an image build in CI

## Runs on free services only

| Need | Service | Free tier |
|---|---|---|
| LLM | Groq (`gpt-oss-120b`, `gpt-oss-20b`) | Free tier, rate-limited |
| Maps, places, geocoding | OpenStreetMap: OpenFreeMap tiles, Overpass, Photon, Wikidata | Free public services (fair use) |
| Routing / transit | Valhalla (FOSSGIS), Transitous | Free (Transitous: open-source, non-commercial) |
| Terrain / 3D models | Mapterhorn DEM, OSM 3D Model Repository | Free |
| Weather / FX | Open-Meteo, Frankfurter | Free |
| Flights / hotels (optional) | Duffel test mode, LiteAPI sandbox; estimates otherwise | Free |
| Photo storage | SeaweedFS locally; Supabase Storage (1 GB) or Backblaze B2 (10 GB) via the S3 API | Free |
| Chat apps | Telegram, Discord bots; BlueBubbles (self-hosted on a Mac) | Free |
| API + worker | Render free web service (Docker) | 512 MB, sleeps after 15 idle min, 750 h/month |
| Queue / pub-sub | Render Key Value | 25 MB, no command cap |
| Database | Neon Postgres | 0.5 GB, 100 CU-hours/month, scales to zero |
| Web app | Vercel Hobby | Free for non-commercial use |
| Tracing (optional) | Langfuse Cloud Hobby | 50k units/month |
| CI | GitHub Actions | 2,000 min/month on private repos |

## Deploy for free

1. **Postgres:** create a Neon project and copy its *direct* connection string (not the `-pooler` one; the API
   opens a connection per request instead of holding a pool). Migrations run on API startup.
2. **Photos:** make a private bucket `wayfare` on Supabase Storage (Storage → S3 access keys) or Backblaze B2.
3. **Backend:** Render → New → Blueprint → this repo. `render.yaml` creates the API (Docker, free) and Key Value
   (free) and asks for `DATABASE_URL`, `WEB_URL`, `GROQ_API_KEY`, `WAYFARE_CONTACT` and the `S3_*` settings.
4. **Web:** Vercel → import the repo, root directory `apps/web`, env `NEXT_PUBLIC_API_URL=https://<api>.onrender.com`.
   Then set the API's `WEB_URL` to the Vercel URL.
5. **Telegram (optional):** set the bot settings on Render, then point the webhook at the API:
   `curl "https://api.telegram.org/bot$TOKEN/setWebhook?url=https://<api>.onrender.com/webhooks/telegram&secret_token=$TELEGRAM_WEBHOOK_SECRET"`.

What the free tier means in practice:

- The API sleeps after 15 idle minutes and takes about a minute to wake. Telegram retries webhooks, so messages
  still arrive. The Discord relay only listens while awake. To keep it awake, ping `/health` every 10 minutes
  from a free uptime monitor; one always-on service (~744 h) fits in Render's 750 free hours. `/health` doesn't
  touch Postgres, so it doesn't spend Neon hours.
- PDFs are rendered without the day maps (`PDF_MAPS=0`); they link to the live maps instead. On a host with 1 GB
  or more, set `PDF_MAPS=1`.
- Groq's free tier is rate-limited. `LLM_RUNS_PER_HOUR` (default 60) caps chat turns across all users and channels;
  past it, or when Groq says no, chats get "try again in a few minutes" instead of an error.
| Database / queue | Postgres + Redis (Docker locally; free hosted tiers chosen in M5) | Free |

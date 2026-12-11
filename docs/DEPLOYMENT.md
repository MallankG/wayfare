# Deploying Wayfare (free tier)

This puts Wayfare online so it doesn't depend on your laptop. Every service below has a free plan. Expect about
45 minutes the first time.

```
 Browser ──► Vercel (web app)
                │
                ▼
         Northflank (always on)
         ├─ wayfare-api     API + Discord relay
         ├─ wayfare-worker  AI planning, photos, PDFs
         └─ Redis add-on    queue, live events, rate limits
                │
                ▼
         Supabase: Postgres (session pooler) + Storage (S3 API)

 Telegram / Discord / iMessage ──webhooks──► wayfare-api
```

## Choosing the backend host

| | Northflank Sandbox (recommended) | Render free (fallback) |
|---|---|---|
| Background worker | yes, a real second service | no free workers; the worker runs inside the web service |
| Sleeps when idle | never | after 15 min; ~1 min to wake |
| Redis | free add-on | free Key Value (25 MB) |
| Discord bot | always connected | only while awake |
| Limits | 2 services, 2 jobs, 1 add-on, up to $20/month of resources | 512 MB, 750 h/month |
| Card | may ask for a payment method to verify | none |

Both use the same Docker image; the `ROLE` variable decides what a container runs. Steps 1–4 are the same either
way.

## What you need

| Account | Used for |
|---|---|
| [Groq](https://console.groq.com) | the AI models (free, rate-limited) |
| [Supabase](https://supabase.com) | Postgres (500 MB) and photo storage (1 GB); 5 GB egress a month |
| [Northflank](https://northflank.com) or [Render](https://render.com) | API, worker, Redis |
| [Vercel](https://vercel.com) | the web app (Hobby) |
| [Langfuse](https://cloud.langfuse.com) (optional) | agent traces (Hobby) |

Keep a scratch file open. Filling a copy of `.env.example` as you go is easiest, because step 4 checks it.

## 1. Groq API key

console.groq.com → **API Keys** → **Create API Key** → `GROQ_API_KEY`.

## 2. Supabase project and database

1. supabase.com → **New project**. Pick a region (note it, e.g. `eu-central-1`) and set a strong database password.
2. Top bar → **Connect** → **Session pooler** (not *Direct*: the direct host is IPv6-only on the free plan, and most
   hosts reach out over IPv4). Copy the URI and put your password in it:
   ```
   postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```
   That's `DATABASE_URL`, pasted as-is. If the password has symbols like `@` or `#`, URL-encode them (`@` → `%40`).

You don't create tables by hand. Migrations run on API startup (and in step 4). Every table gets row-level security,
so Supabase's auto-generated REST API can't read them.

> **Pausing:** Supabase pauses free projects after a week with no database activity. The `keepalive` GitHub workflow
> (step 9) touches the database every 3 days to prevent it.

## 3. Supabase Storage (photos)

1. **Storage** → **S3 Configuration** (under Settings) → turn on **Enable connection via S3 protocol**.
   Without it, signed photo links don't work.
2. Copy:
   - `S3_ENDPOINT` = the endpoint shown, `https://<project-ref>.supabase.co/storage/v1/s3`
   - `S3_REGION` = the region shown
3. **New access key** → `S3_ACCESS_KEY` (Access key ID) and `S3_SECRET_KEY` (Secret access key).
4. `S3_BUCKET` = `wayfare`. Step 4 creates it if it's missing. If you create it yourself, keep it **private**.

## 4. Check everything before deploying

Put the values from steps 1–3 in the repo-root `.env`, plus:

```
SHARE_SECRET=<any long random string, e.g. from: openssl rand -hex 32>
WAYFARE_CONTACT=<your email or a URL; public map services ask for one>
WEB_URL=https://example.com   # updated in step 7
```

Comment out `WAYFARE_ENV=dev`, then run:

```bash
cd services/api && uv run python -m api.setup
```

It runs the migrations on Supabase, creates the bucket, writes, reads and signs a test file, and checks Redis and
your keys. Redis will fail at this point (it's local-only until the host is up). Fix anything else it marks ✗.

## 5a. Backend on Northflank (recommended)

1. Sign up → **Create project** (same region as Supabase if offered).
2. **Add-on → Redis** → name `wayfare-redis`, smallest size. When it's running, its **Connection details** show a
   `redis://…` (or `rediss://…`) URL.
3. **Secret groups → Create** → `wayfare-env`, applied to all services in the project:
   - every variable from your `.env` (steps 1–4), except `WAYFARE_ENV`;
   - `WEB_URL` = `https://example.com` for now;
   - **Link add-on** → `wayfare-redis` → its connection string as `REDIS_URL`;
   - `TRUST_PROXY=1`, `DB_POOL=on`, `PDF_MAPS=0`.
4. **Create service → Combined service** → `wayfare-api`:
   - repository: this repo, branch `main`;
   - build: **Dockerfile**, build context `/services`, Dockerfile `/services/Dockerfile`;
   - environment: `ROLE=api`;
   - networking: port `8000`, HTTP, **public**;
   - health check: HTTP `GET /health` on 8000;
   - compute: the 0.2 vCPU / 512 MB plan.
5. **Create service → Deployment service** → `wayfare-worker`:
   - deploy from the build of `wayfare-api` (Northflank's internal build source), branch `main`;
   - environment: `ROLE=worker`, `WORKER_MAX_JOBS=2`;
   - no ports;
   - compute: the 0.2 vCPU / 512 MB plan.
6. When `wayfare-api` is running, open its public URL + `/health` and check you get `{"ok":true}`. That URL is
   `API_URL`.

**Budget:** the Sandbox covers up to $20 a month of resources. At Northflank's rates ($0.01667 per vCPU-hour,
$0.00833 per GB-hour), each 0.2 vCPU / 512 MB service is about $5.50 a month. Two services plus a small Redis is
roughly $13–16. A 1 GB worker (to turn on `PDF_MAPS=1`) costs about $12 by itself, which would likely go over;
check the cost estimate the dashboard shows before you resize.

## 5b. Backend on Render (fallback, no card)

1. Render → **New → Blueprint** → this repo. `render.yaml` creates `wayfare-api` (Docker, free, `ROLE=all`: API and
   worker in one process) and `wayfare-redis` (Key Value, free).
2. Fill in the variables it asks for: `DATABASE_URL`, `GROQ_API_KEY`, `WEB_URL` (`https://example.com` for now),
   `WAYFARE_CONTACT` and `S3_*`. Secrets like `SHARE_SECRET` are generated.
3. When it's live, `<url>/health` → `{"ok":true}`. That's `API_URL`.

The service sleeps after 15 idle minutes. To keep it awake, have a free uptime monitor fetch `/health` every 10
minutes (one always-on service fits in Render's 750 free hours).

## 6. Web app on Vercel

1. **Add New → Project** → import this repo → **Root Directory** `apps/web`.
2. Environment variable `NEXT_PUBLIC_API_URL` = `API_URL` (no trailing slash).
3. **Deploy** and note the URL, e.g. `https://wayfare-xyz.vercel.app`.

## 7. Connect them

Set `WEB_URL` to the Vercel URL: in the `wayfare-env` secret group (Northflank) or the service's Environment
(Render). Then restart the API and worker. `WEB_URL` is used for browser access (CORS), share links and PDF rendering.

Open the Vercel URL, start a trip and say "4 days in Lisbon in May, mid budget".

## 8. Chat apps (optional)

**Telegram**

1. @BotFather → `/newbot` → token and username. For groups: `/setprivacy` → **Enable**.
2. Add `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` and a random `TELEGRAM_WEBHOOK_SECRET` to the environment.
3. Point Telegram at the API:

   ```bash
   curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=<API_URL>/webhooks/telegram&secret_token=<TELEGRAM_WEBHOOK_SECRET>"
   ```

**Discord**

1. discord.com/developers → **New Application** → **Bot** → **Reset Token**.
2. OAuth2 → URL Generator: scopes `bot` and `applications.commands` (for /plan, /status, /export, /newtrip, /help); permissions *Send Messages*, *Read Message History*, *Attach Files*,
   *Create Polls*. Use the URL to add the bot to your server.
3. Add `DISCORD_BOT_TOKEN` and a random `DISCORD_GATEWAY_SECRET` to the environment. The relay runs inside
   `wayfare-api`.

**iMessage** needs a BlueBubbles server on an always-on Mac. Set `BLUEBUBBLES_URL`, `BLUEBUBBLES_PASSWORD` and
`IMESSAGE_WEBHOOK_SECRET`, and point BlueBubbles' webhook at `<API_URL>/webhooks/imessage/<IMESSAGE_WEBHOOK_SECRET>`.

## 9. GitHub Actions secrets

Repo → **Settings → Secrets and variables → Actions**:

| Secret | Used by |
|---|---|
| `API_URL` | `keepalive`: touches the database every 3 days so Supabase doesn't pause the project |
| `GROQ_API_KEY`, `WAYFARE_CONTACT` | `evals`: weekly live quality checks (optional) |

Regular CI needs no secrets.

## 10. Tracing (optional)

Langfuse project → API keys → add `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. Each planning run then shows up as
a trace, grouped by trip.

## Settings reference

| Variable | Image default | Meaning |
|---|---|---|
| `ROLE` | `all` | `all` = API + worker in one process; `api`; `worker` |
| `LLM_RUNS_PER_HOUR` | 60 | AI planning turns per hour, across everyone (keeps you inside Groq's free tier) |
| `LLM_RUNS_PER_TRIP_HOUR` | 20 | The same, per trip |
| `MODEL_MAX_TOKENS` | 16384 | Output cap per AI call |
| `WORKER_MAX_JOBS` | 2 | Background jobs at once; PDFs and photo decodes still run one at a time |
| `PDF_MAPS` | 0 | `1` puts day maps in PDFs; needs a worker with about 1 GB |
| `DB_POOL` | `off` | `off`: a connection per request, nothing held (512 MB hosts); `on`: a small recycled pool |
| `MAX_PHOTOS_PER_TRIP` / `MAX_PHOTOS_TOTAL` | 200 / 2500 | Keeps photos within Supabase's 1 GB |
| `HTTP_CACHE_MAX_ROWS` | 3000 | Map/route/weather cache rows in Postgres |
| `TRUST_PROXY` | 1 | Use the proxy's client IP for rate limits |

## Ready-made trips

The feed ships with the code: the API loads `services/api/api/feed/data/*.json` on startup. To add the popular trips
in `api/feed/popular.yaml`, plan them with the real agents (about a minute each), then commit and push:

```bash
cd services/api && uv run python -m api.feed generate
```

## Updating

Pushing to `main` rebuilds the backend (Northflank and Render both build on push) and the web app (Vercel).
Migrations run when the new API starts.

## Troubleshooting

| Symptom | Check |
|---|---|
| `api.setup`: database ✗ "network unreachable" | You used the direct host. Use the **Session pooler** string. |
| `api.setup`: database ✗ password failed | The pooler username is `postgres.<project-ref>`, not `postgres` |
| `api.setup`: storage ✗ | S3 connection enabled in Supabase? Endpoint ends in `/storage/v1/s3`? Region matches? |
| Photos don't display | Signed links need the S3 connection enabled (step 3.1) |
| Web app shows network errors | `NEXT_PUBLIC_API_URL` on Vercel; `WEB_URL` matches the Vercel URL exactly |
| "Wayfare's AI isn't configured" | `GROQ_API_KEY` on the **worker** (Northflank) |
| "try again in a few minutes" | Groq's free limit or `LLM_RUNS_PER_HOUR` was reached; it resets within the hour |
| Planning never starts (Northflank) | `wayfare-worker` running? Both services share the same `REDIS_URL`? |
| PDF export fails | `WEB_URL` must be the public Vercel URL (the worker opens its print page) |
| Supabase project paused | Restore it in the dashboard; set the `API_URL` secret so `keepalive` runs |
| Telegram silent | `curl https://api.telegram.org/bot<TOKEN>/getWebhookInfo` |

# Deploying Wayfare (free tier)

This guide puts Wayfare online so it doesn't depend on your laptop. Every service below has a free plan, and none
needs a credit card except where noted. Expect about 30–45 minutes the first time.

```
 Browser ──► Vercel (web app) ──► Render web service (API + job worker + Discord relay, 512 MB)
                                        │            │             │
                                        ▼            ▼             ▼
                               Render Key Value    Neon        Supabase Storage / B2
                               (queue, events,   (Postgres)   (photos, landmark models)
                                rate limits)
 Telegram / Discord / iMessage ──webhooks──► Render web service
```

## What you need

| Account | Used for | Free plan |
|---|---|---|
| GitHub | the code (already set up) | yes |
| [Groq](https://console.groq.com) | the AI models | yes, rate-limited |
| [Neon](https://neon.com) | Postgres database | 0.5 GB, scales to zero |
| [Supabase](https://supabase.com) **or** [Backblaze B2](https://www.backblaze.com/cloud-storage) | photo storage | 1 GB / 10 GB |
| [Render](https://render.com) | API + worker + queue | 512 MB web service + 25 MB Key Value |
| [Vercel](https://vercel.com) | the web app | Hobby plan |
| [Langfuse](https://cloud.langfuse.com) (optional) | agent traces | Hobby plan |

Keep a scratch note open: you'll copy keys between dashboards.

## 1. Groq API key

1. Sign in at console.groq.com → **API Keys** → **Create API Key**.
2. Note it as `GROQ_API_KEY`.

## 2. Postgres on Neon

1. Create a project (pick the region closest to where Render will run, e.g. US East or Frankfurt).
2. **Connect** → pick the **direct** connection (turn *Connection pooling* off). The string looks like
   `postgresql://user:pass@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`.
3. Note it as `DATABASE_URL`. Paste it as-is; the API accepts `postgres://` and `sslmode=…`.

You don't need to create tables: the API runs its migrations on startup.

> Why direct, not pooled: the deploy image opens a connection per request and holds none while idle. That keeps
> memory low and lets Neon scale to zero, which saves its free compute hours.

## 3. Photo storage

**Option A, Supabase Storage (1 GB):**

1. Create a project → **Storage** → **New bucket** → name `wayfare`, **private**.
2. **Project Settings → Storage → S3 Connection**. Note:
   - `S3_ENDPOINT`: the endpoint shown, e.g. `https://<ref>.supabase.co/storage/v1/s3`
   - `S3_REGION`: the region shown, e.g. `us-east-1`
3. **S3 Access Keys → New access key**. Note `S3_ACCESS_KEY` and `S3_SECRET_KEY`.

**Option B, Backblaze B2 (10 GB):**

1. **Buckets → Create a Bucket** → `wayfare` (names are global; pick another if taken and use it as `S3_BUCKET`),
   **Private**.
2. **Application Keys → Add a New Application Key**, scoped to that bucket, read and write.
3. Note:
   - `S3_ENDPOINT`: `https://s3.<region>.backblazeb2.com` (the bucket page shows the endpoint)
   - `S3_REGION`: the `<region>` part, e.g. `us-west-004`
   - `S3_ACCESS_KEY`: the keyID
   - `S3_SECRET_KEY`: the applicationKey

## 4. Backend on Render

1. Render dashboard → **New → Blueprint** → connect GitHub → pick the Wayfare repo.
2. Render reads `render.yaml` and proposes two resources:
   - `wayfare-api`: Docker, Free
   - `wayfare-redis`: Key Value, Free
3. Fill in the values it asks for:

| Variable | Value |
|---|---|
| `DATABASE_URL` | from step 2 |
| `GROQ_API_KEY` | from step 1 |
| `WEB_URL` | put `https://example.com` for now; you'll fix it after step 5 |
| `WAYFARE_CONTACT` | an email or URL. Public map services ask for one, and requests without it may be refused. |
| `S3_ENDPOINT`, `S3_REGION`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | from step 3 |
| `TELEGRAM_*`, `DISCORD_BOT_TOKEN`, `LANGFUSE_*` | leave empty unless you're setting those up (steps 7–9) |

`SHARE_SECRET`, `TELEGRAM_WEBHOOK_SECRET` and `DISCORD_GATEWAY_SECRET` are generated for you.

4. **Apply**. The first build takes about 8–12 minutes (it installs headless Chromium for PDF export).
5. When it's live, open `https://<your-service>.onrender.com/health`. It should show `{"ok":true}`.
6. Note the service URL as `API_URL`.

The free web service sleeps after 15 idle minutes and takes about a minute to wake on the next request. See
"Keeping it awake" below.

## 5. Web app on Vercel

1. Vercel → **Add New → Project** → import the Wayfare repo.
2. **Root Directory**: `apps/web`. Vercel detects Next.js.
3. **Environment Variables**: `NEXT_PUBLIC_API_URL` = your `API_URL` (no trailing slash).
4. **Deploy**. Note the URL, e.g. `https://wayfare-xyz.vercel.app`.

## 6. Connect the two

1. Render → `wayfare-api` → **Environment** → set `WEB_URL` to the Vercel URL → **Save** (it redeploys).
2. Open the Vercel URL, start a trip and say "4 days in Lisbon in May, mid budget".

`WEB_URL` matters for three things: browser access (CORS), share links, and PDF rendering (the API opens the web
app's print page).

## 7. Telegram (optional)

1. In Telegram, message **@BotFather** → `/newbot` → note the token and the bot's username.
2. To use it in groups: `/setprivacy` → **Enable**. The bot then only sees commands, mentions and replies.
3. Render → Environment: set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_BOT_USERNAME`. Copy the generated
   `TELEGRAM_WEBHOOK_SECRET`.
4. Point Telegram at the API (run locally, with your values):

```bash
curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=<API_URL>/webhooks/telegram&secret_token=<TELEGRAM_WEBHOOK_SECRET>"
```

5. Add the bot to a group and send `/newtrip`.

## 8. Discord (optional)

1. discord.com/developers → **New Application** → **Bot** → **Reset Token** → note it.
2. **OAuth2 → URL Generator**: scopes `bot`; permissions *Send Messages*, *Read Message History*, *Attach Files*,
   *Create Polls*. Open the URL and add the bot to your server.
3. Render → Environment: set `DISCORD_BOT_TOKEN`. The relay starts inside the same container (it uses the generated
   `DISCORD_GATEWAY_SECRET`).
4. In a channel, mention the bot: `@Wayfare plan a weekend in Porto`.

The relay keeps a live connection to Discord, so it only listens while the service is awake.

## 9. Tracing with Langfuse (optional)

1. cloud.langfuse.com → new project → **API Keys**.
2. Render → Environment: set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`.

Each planning run then shows up as a trace, grouped by trip.

## 10. GitHub Actions secrets (optional)

The weekly live evals need `GROQ_API_KEY` and `WAYFARE_CONTACT` as repository secrets: **Settings → Secrets and
variables → Actions**. Without them the eval job skips itself; regular CI doesn't need any secrets.

## Keeping it awake (optional)

Render's free plan includes 750 hours a month, and one always-on service uses about 744. To avoid the one-minute
wake-up:

1. Create a free monitor at an uptime service (UptimeRobot, Better Stack, cron-job.org).
2. Have it fetch `<API_URL>/health` every 10 minutes.

`/health` never touches the database, so this doesn't use Neon's compute hours, and Neon still scales to zero.

## Settings you might change

All of these are environment variables on the Render service:

| Variable | Default (image) | What it does |
|---|---|---|
| `LLM_RUNS_PER_HOUR` | 60 | AI planning turns per hour across everyone. Keeps you inside Groq's free tier. |
| `LLM_RUNS_PER_TRIP_HOUR` | 20 | The same, per trip, so one busy group can't use them all |
| `MODEL_MAX_TOKENS` | 16384 | Output cap per AI call |
| `PDF_MAPS` | 0 | `1` puts day maps in PDFs. Needs about 1 GB of RAM. |
| `WORKER_MAX_JOBS` | 2 | Background jobs at once. Memory-heavy ones (PDFs, photos) still run one at a time. |
| `MAX_PHOTOS_PER_TRIP` / `MAX_PHOTOS_TOTAL` | 200 / 2500 | Keeps photo storage under ~1 GB |
| `HTTP_CACHE_MAX_ROWS` | 3000 | Size of the map/route/weather cache in Postgres |
| `RUN_WORKER` | 1 | `0` if you run the worker as its own service (`arq api.worker.WorkerSettings`) |
| `DB_POOL` | off | Remove it to hold a connection pool (faster on a paid, always-on database) |

## Updating

Pushing to `main` redeploys both: Render rebuilds the image, and Vercel rebuilds the web app. Database migrations
run automatically when the new API starts.

## Troubleshooting

| Symptom | Check |
|---|---|
| Web app shows network errors | `NEXT_PUBLIC_API_URL` on Vercel, and `WEB_URL` on Render matching the Vercel URL exactly |
| "Wayfare's AI isn't configured" | `GROQ_API_KEY` on Render |
| "try again in a few minutes" | Groq's free limit, or `LLM_RUNS_PER_HOUR`, was reached. It resets within the hour. |
| Photos stuck on processing | the `S3_*` values; the API logs show storage errors |
| PDF export fails | `WEB_URL` must be reachable from Render (the API renders the web app's print page) |
| Telegram silent | `getWebhookInfo`: `curl https://api.telegram.org/bot<TOKEN>/getWebhookInfo` |
| Service suspended mid-month | Render hours (750) or Neon compute hours were used up. Keep one service awake at most. |
| API won't start: "SHARE_SECRET must be set" | it was removed from Environment; add any long random string |

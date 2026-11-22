# Building a multi-agent travel planner that runs on free tiers, in 512 MB

*How Wayfare's architecture was chosen, what each piece is for, and how a PDF export nearly didn't fit.*

---

Planning a group trip usually dies in the group chat. Someone wants beaches, someone has a €400 budget, someone
"doesn't mind", and nobody owns the spreadsheet. Wayfare is my attempt at fixing that. You chat with it on the web,
or add it to a Telegram, Discord or iMessage group. Everyone says what they want, and a team of AI agents comes back
with two or three timed, budget-checked, day-by-day itineraries for the group to vote on. You can then edit the plan
on a canvas, see each day on a 3D OpenStreetMap map, pin trip photos to a 3D scrapbook and export it all to PDF.

I set myself two constraints: the architecture had to be something I'd defend in a design review, and **everything
had to run on free tiers**. That second constraint ended up shaping most of the interesting decisions.

## 1. The agents: an LLM for judgment, code for arithmetic

The planner is a LangGraph graph of specialists, with one agent that talks to people:

- **Concierge.** The only agent users see. It asks follow-up questions, decides when there's enough to plan, and
  turns "make day 2 slower" into a refinement request.
- **Group aggregator.** Merges everyone's preferences. Hard constraints (the lowest budget cap, the dates everyone
  can make, dietary needs) are merged by plain code, not the model. It then writes 2–3 *variant briefs* that
  genuinely trade off against each other: budget-smart, balanced, splurge.
- **Transport, lodging and day planner.** They pick flights or trains, hotels near where each day happens, and the
  stops for every day, from real OpenStreetMap places.
- **Scheduler and validator.** They turn an ordered list of stops into a timeline.

The key decision is that **the LLM never does arithmetic.** It decides *what* to do and *in which order*. Deterministic
code decides *when*: travel time between stops (from real routing), opening hours, meal windows and buffers. Code also
picks walk, transit or taxi for every leg by scoring time against money for the trip's budget. A validator then checks
budget sums, opening hours, overlaps and travel feasibility. Failures go back to the agent responsible, at most twice.

Two smaller choices paid off:

- **Typed hand-offs everywhere.** Every agent reads and writes a Pydantic model through structured output. There are
  no free-text hand-offs between agents, so a bad output fails validation loudly instead of quietly corrupting the next
  step.
- **Group variants run in parallel** using LangGraph's `Send` fan-out, so three variants take about as long as one.

**Models:** open-weight `gpt-oss-120b` / `gpt-oss-20b` on Groq's free tier. The larger model handles judgment-heavy
steps and the smaller one handles extraction.

## 2. Open data instead of paid APIs

The original plan used Google Maps and Amadeus. Amadeus shut down its self-service APIs, and Google Maps isn't free at
any useful volume. So the stack moved to open data:

| Need | Source |
|---|---|
| Places, geocoding | OpenStreetMap via Overpass and Photon, enriched from Wikidata |
| Routing | Valhalla (walk, drive) and Transitous (public transport) |
| Maps | OpenFreeMap vector tiles, with buildings extruded to their real height |
| Terrain and 3D landmarks | Mapterhorn elevation, plus openly licensed glTF models from the OSM 3D Model Repository |
| Weather and currency | Open-Meteo, Frankfurter |
| Flights and hotels | Duffel and LiteAPI in test mode, falling back to labelled estimates |

Public services have quirks you only learn by hitting them. Overpass mirrors time out on big radius queries
(bounding-box queries fixed that), and some return a `remark` instead of an error. Wikimedia rejects requests without
contact details in the User-Agent. Photon happily returns the wrong city's namesake. Every tool call has a timeout, a
retry and a cache, and every agent degrades to a labelled estimate instead of failing the plan.

## 3. The backend: queue everything slow

A plan takes 30–90 seconds, and Telegram expects a webhook to answer within a few seconds. So the API (FastAPI)
never runs an LLM itself. It stores the message, enqueues a job on **arq + Redis**, and returns.

- **Progress streaming.** The worker writes events to a Redis list per run. The browser reads it over SSE from any
  offset, so a dropped connection, or a second API instance, replays exactly what it missed. I chose this over pub/sub
  so there's no subscribe-before-publish race.
- **Rooms.** A room's WebSockets fan out over Redis pub/sub.
- **Canvas edits** are typed patch operations (move, update, remove, add, lock), applied with compare-and-swap on a
  version number. History is append-only, so undo means restoring an earlier version. No LLM is involved, so edits
  re-time a day in the time a few routing calls take.
- **Chat channels.** Telegram, Discord and iMessage (via a self-hosted BlueBubbles server) each normalise to one
  `ChatEvent` and render one outbound message type. The agents have no idea which app they're talking to. Webhooks are
  idempotent on the platform's message id.

## 4. The hard part: free tiers mean 512 MB

The free hosting options in late 2026 look roughly like this:

- **Render:** one free web service with 512 MB of RAM that sleeps after 15 idle minutes. Background workers are not
  free.
- **Cloud Run:** needs a billing account.
- **Hugging Face Spaces:** CPU Basic is now gated for free accounts.
- **Neon:** gives 0.5 GB of Postgres and 100 compute-hours a month.
- **Upstash Redis:** gives 500K commands a month. arq polls Redis twice a second, which uses that up in about four
  days. Render's free Key Value (25 MB, no command cap) became the queue instead.

So the API, the job worker and the Discord relay all had to share **one 512 MB container**. arq's `Worker` runs fine
inside FastAPI's event loop, so `RUN_WORKER=1` starts it in the app's lifespan. They're still separate roles: on a
paid host you drop the flag and run them as two services, with no code change.

Then I measured, with the container capped at exactly 512 MB like the real host.

### What was eating the memory

I read the cgroup's `memory.stat` (anonymous memory, not the reclaimable file cache, which made the first numbers
look scarier than they were).

| State | Anonymous memory |
|---|---|
| API + worker, idle | ~124 MB |
| Rendering the scrapbook PDF (no maps) | ~297 MB peak |
| Rendering the itinerary PDF with 4 day maps | **~589 MB peak (OOM-killed)** |

PDF export works by opening the same React page users see in headless Chromium, so the PDF can't drift from the app.
The itinerary page draws a MapLibre map per day, which in headless Chromium means software WebGL (SwiftShader).

My first fix was obvious: draw the maps **one at a time**, snapshot each to an image, and destroy the map before
drawing the next. The page then never held more than one WebGL context. It barely helped. The peak went from 589 MB
to 586 MB. Tracing memory over time showed why: **the first WebGL map alone costs about 280 MB**, and Chromium doesn't
give it back when the context dies. Chromium flags (`--renderer-process-limit`, smaller V8 heaps, other SwiftShader
backends) made no difference either.

So the honest answer was a setting, not a trick. `PDF_MAPS=0` on the free tier renders PDFs without the day maps and
prints a link to the live maps instead. That fits easily. On a host with 1 GB or more, you turn maps back on. The
one-map-at-a-time code stays, because it lowers the peak whenever maps are on.

### The quieter memory bugs

These were less dramatic but just as likely to take the box down:

- **Photo processing held three full-size copies.** The pipeline rotated (EXIF orientation) and converted to RGB at
  full size, *then* shrank to 2048 px. For a 40 MP photo that's roughly 450 MB in a few hundred milliseconds. Now it
  shrinks in place first (JPEGs decode at reduced size), then rotates the small copy. It also moved off the event
  loop into a thread, because the worker now shares a process with the API, and a 2-second decode was freezing every
  WebSocket.
- **Two heavy jobs at once.** With two worker slots, two PDF renders, or a render plus a photo decode, could
  overlap. A single per-process semaphore now lets one heavy job run at a time. Chat turns, which are mostly I/O,
  aren't gated.
- **Idle database connections.** A connection pool holds memory and, worse, keeps Neon's compute awake. Leave a free
  uptime ping on and the database stays awake around the clock: about 186 compute-hours against a 100-hour allowance.
  The deploy image uses `NullPool` and Neon's direct connection string, so the database actually sleeps.
- **Small things that only grow.** An unbounded in-memory PDF cache, run event logs (full itineraries) kept for an
  hour in a 25 MB Redis, and PDF bytes kept as job results. All now have caps or shorter lifetimes. `MALLOC_ARENA_MAX=2`
  stops glibc creating a malloc arena per thread, which fragments memory once boto3 and Pillow start threads.

After all of that, a stress test (a 48 MP photo upload plus both PDF renders at the same moment) peaked at **163 MB**
of anonymous memory, with no OOM.

## 5. Protecting the free quotas

Free tiers fail in an ugly way: one noisy user takes the service down for everyone. So limits sit at every layer:

- **Per-client rate limits** in Redis (fixed window, `INCR` + `EXPIRE` in one transaction) on every costly route:
  creating rooms, joining, chat messages, uploads, PDFs, edits. Members are limited per member key rather than per
  IP. Friends on the same Wi-Fi don't share a budget, and a forged `X-Forwarded-For` can't buy more.
- **A global LLM cap** (`LLM_RUNS_PER_HOUR`) plus a per-trip cap. No header trick gets around these, and they're what
  actually protect the Groq free tier. Past the cap, or when Groq itself says no, the chat says "try again in a few
  minutes" rather than showing an error.
- **Output caps on every LLM call** (`max_tokens`, a timeout, bounded retries).
- **Bounded storage**, because 0.5 GB of Postgres and 1 GB of object storage fill fast. The last 50 itinerary
  versions are kept (every canvas drag is a version), only the latest PDF per itinerary, and photos are capped per
  trip and in total.
- **Back-pressure at the door.** `uvicorn --limit-concurrency` answers 503 instead of accepting connections until
  memory runs out.

## 6. Schema changes without a DBA

Until deploy, the API created tables at startup. Before the first real database existed, that became Alembic:

- Migrations run on startup under a Postgres advisory lock, so two instances booting together don't race.
- An existing pre-Alembic dev database is detected and stamped instead of re-created.
- A test checks that the migrations produce exactly the models' schema, so a model change without a migration fails
  CI.

## 7. The deploy

| Piece | Free home |
|---|---|
| API + worker + Discord relay | Render free web service (Docker), 512 MB |
| Queue, events, pub/sub, rate limits | Render Key Value, 25 MB |
| Postgres | Neon (scales to zero) |
| Photos | Supabase Storage or Backblaze B2, over the S3 API |
| Web | Vercel Hobby |
| Tracing | Langfuse Cloud Hobby: one trace per agent run, grouped by trip |
| CI | GitHub Actions: lint, types and tests on every push; a Docker build; live evals weekly |

The live evals are worth a note. A set of golden trips (solo, luxury couple, a six-friend budget group, multi-country
rail, named must-visits) runs the whole graph against the real LLM and real map services. Each case is scored on
captured constraints, must-visits actually scheduled, and zero validator errors. They spend real quota, so they run
weekly and on demand, not on every push.

## What I'd tell someone starting the same thing

1. **Measure under the real limit.** `docker run --memory=512m` found in ten minutes what reading code never would
   have. Read anonymous memory, not the total.
2. **Keep the LLM out of arithmetic.** Let it choose, and let code check. Typed outputs turn bad generations into
   loud errors.
3. **Free tiers are mostly about quotas, not price.** Command caps, compute hours and storage are what break you.
   Design for them up front: no idle connections, bounded history, a global cap on the expensive thing.
4. **Prefer a knob to a clever hack.** One honest setting (`PDF_MAPS`) beat an afternoon of Chromium flags.

---

*Stack: Next.js 16, FastAPI, LangGraph, Groq (`gpt-oss`), Postgres, Redis/arq, MapLibre + OpenStreetMap,
Three.js, Playwright. Diagrams: [docs/ARCHITECTURE.md](ARCHITECTURE.md).*

---

## Short versions for posting

**LinkedIn**

> I built Wayfare: a multi-agent travel planner you can add to a Telegram, Discord or iMessage group. Everyone
> drops their budget and vibe, and a team of LangGraph agents comes back with 2–3 timed, budget-checked itineraries
> to vote on, with 3D OpenStreetMap day maps, a shared editing canvas and a photo scrapbook.
>
> The constraint that made it interesting: it runs entirely on free tiers, which means 512 MB for the API, the job
> worker and a headless Chromium that renders PDFs.
>
> What I learned:
> • The LLM picks *what* and *in which order*; deterministic code does the times, routes and money, and a validator
> checks every plan.
> • One WebGL map in headless Chromium costs ~280 MB. Drawing maps one at a time barely helped, so on 512 MB the PDF
> links to live maps instead.
> • The quiet killers were a photo pipeline holding 3 full-size copies, a DB pool keeping a scale-to-zero Postgres
> awake, and caches with no cap. Peak memory under a stress test went from an OOM at 589 MB to 163 MB.
> • Free tiers break on quotas, not price: Redis command caps, compute hours, 0.5 GB of storage. Design for them on
> day one.
>
> Full write-up 👇

**X thread**

> 1/ I built a multi-agent travel planner that runs entirely on free tiers. The hardest part wasn't the agents. It
> was 512 MB. 🧵
>
> 2/ The agents: a Concierge talks to you; specialists handle transport, hotels and days. The LLM never does maths:
> code computes travel times, opening hours and budgets, and a validator sends failures back.
>
> 3/ Free hosting = one 512 MB box with no background workers. So the API, the job queue worker and a Discord relay
> share one process, as separate roles you can split later with no code change.
>
> 4/ PDF export renders the real page in headless Chromium. 4 day maps → 589 MB → OOM. Drawing maps one at a time
> barely helped: the first WebGL context alone is ~280 MB. Fix: a setting. Free tier links to live maps.
>
> 5/ The quiet bugs: photos processed at full size (3 copies of a 40 MP image), a DB pool keeping Neon awake 24/7,
> unbounded caches. After fixing them, the stress-test peak dropped from an OOM to 163 MB.
>
> 6/ Lesson: free tiers break on quotas (Redis commands, compute hours, storage), not price. Global caps, bounded
> history, no idle connections. Write-up below.

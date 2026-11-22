# Wayfare: interview questions and answers

Questions an interviewer is likely to ask about this project, with answers grounded in what was actually built.
The main engineering problem is first: **memory usage on a 512 MB free-tier instance**.

---

## Part 1. The main problem: memory on 512 MB

### Q1. What was the hardest engineering problem in the project?

Fitting the backend into 512 MB. The free host (Render) gives one 512 MB web service and no free background workers,
so the FastAPI API, the arq job worker, the Discord relay and headless Chromium (for PDF export) share one container.
The itinerary PDF render got the container OOM-killed: anonymous memory peaked at ~589 MB.

### Q2. How did you measure it?

- Ran the production image with the same limit as the host: `docker run --memory=512m --memory-swap=512m`.
- Read the cgroup's `memory.stat` `anon` value, sampled during each operation. `memory.current` also counts file
  cache (the Chromium binary, fonts), which the kernel reclaims before it OOM-kills, so it overstated the problem.
  `memory.peak` gave the overall high-water mark.
- Measured each operation on its own: idle (~124 MB), scrapbook PDF without maps (~297 MB peak), itinerary PDF with
  four maps (~589 MB, OOM).
- Measured per-library import cost to see what the baseline was made of: FastAPI/pydantic, SQLAlchemy and LangGraph
  dominate, and none of them can be dropped.

### Q3. Why did the PDF use so much memory?

The PDF is the same React page users see, opened in headless Chromium, so web and PDF can't drift apart. That page
draws a MapLibre map per day. In headless Chromium, WebGL runs on SwiftShader (software rendering). A time series of
memory showed the first WebGL map costs ~280 MB, and Chromium keeps that memory after the context is destroyed.

### Q4. What did you try, and what worked?

1. **Sequential maps with snapshots.** Draw one map, snapshot it to a PNG, copy the HTML markers over the image,
   destroy the map, draw the next. Correct, and it bounds the work to one WebGL context, but the peak only went from
   589 to 586 MB. The cost is fixed, not per map.
2. **Chromium flags** (`--renderer-process-limit=1`, `--js-flags=--max-old-space-size`, ANGLE SwiftShader,
   `--disable-dev-shm-usage`). No measurable change.
3. **A setting:** `PDF_MAPS=0` on the free tier renders PDFs without day maps and prints a link to the live maps. A
   host with 1 GB or more turns maps back on. That fits comfortably.

The takeaway: once measurement shows a fixed cost you can't shrink, make it optional rather than keep fighting it.

### Q5. What other memory problems did you find?

- **Photo pipeline:** it rotated (EXIF) and converted to RGB at full size, then shrank. A 40 MP image briefly held
  ~3 full-size copies, around 450 MB. Fix: decode JPEGs at reduced size (`Image.draft`), `thumbnail()` in place
  first, then rotate and convert the 2048 px copy. There's also a pixel-count check *before* decoding, against
  decompression bombs.
- **Two heavy jobs at once:** with two worker slots, two Chromium renders, or a render plus a photo decode, could
  overlap. Fix: an `asyncio.Semaphore(1)` per process around heavy work only; I/O-bound chat turns stay concurrent.
- **Blocking the event loop:** photo decoding ran on the event loop. Once the worker shared a process with the API,
  a big photo froze every request and WebSocket. Fix: `asyncio.to_thread`.
- **Connection pool:** idle connections cost memory on a 512 MB box (see Q8). Fix: `NullPool` on the smallest
  host (`DB_POOL=off`), and a small recycled pool where memory allows.
- **Unbounded growth:** an in-memory PDF cache with no cap, hour-long event logs in a 25 MB Redis, and PDF bytes
  kept as job results. Fix: an 8-entry cap, a 15-minute TTL, and a 60-second result lifetime.
- **Allocator:** `MALLOC_ARENA_MAX=2`, because glibc's default of up to 8 arenas per core fragments RSS once threads
  are involved (boto3, Pillow, `to_thread`).

Result: under a stress test (48 MP upload plus both PDF renders at once), anonymous memory peaked at 163 MB with no
OOM.

### Q5b. How does caching fit the memory budget?

Map, route, weather and FX replies go through two layers:

- **Memory:** an LRU capped by bytes (8 MB) that stores zlib-compressed JSON. OSM replies shrink 5–10×. An entry
  bigger than a quarter of the budget isn't kept in memory, so one huge reply can't flush everything else.
- **Postgres:** a table with a row cap and expired-row pruning. It survives the free instance sleeping, which wipes
  local disk, and the API and worker share it. A repeat lookup went from 836 ms to 26 ms.

Signed photo links are reused while they have an hour left, so browsers keep their cached copy instead of
re-downloading every image on refresh.

### Q5c. Does Render give a worker for free?

No. Render's free plan has web services only, so on Render the worker runs inside the web service (`ROLE=all`), and
both sleep after 15 idle minutes. The recommended host is Northflank's free Sandbox: two always-on services (API and
worker) and a Redis add-on, within $20/month of resources. The same image runs either way.

### Q6. Why not just pay for a bigger instance?

The free-tier constraint was deliberate, and it forced fixes that matter at any size. A pipeline that holds three
full-size copies of an image is a bug on a 64 GB box too; it only shows up later. The roles also stay separate: on a
paid host you drop `RUN_WORKER`, run the API and worker as two services, and turn `PDF_MAPS` on.

### Q7. How would you stop memory regressions from coming back?

- Add a CI job that runs the image with `--memory=512m` and drives a scripted scenario (upload plus both PDFs),
  failing above a threshold based on `memory.peak`.
- Alert on container memory in production.
- Keep the existing unit tests that pin the photo output sizes and storage bounds.

---

## Part 2. Free-tier quotas

### Q8. How does the database choice interact with memory and free limits?

The database is Supabase's free Postgres, which shapes three things:

- **Networking:** the direct host is IPv6-only on the free plan, so the app connects through the IPv4 session
  pooler (Supavisor), which also supports prepared statements.
- **Connections:** idle connections cost memory, so the smallest single-container deploy uses `NullPool` (one
  connection per request). The always-on deploy uses a small recycled pool, because the pooler closes idle
  clients.
- **Pausing:** free projects pause after a week with no database activity. `/health` never touches the database,
  but `/health/db` does, and a GitHub workflow calls it every 3 days.

Storage is bounded to stay under 500 MB (see Q12).

### Q9. Why not Upstash for Redis?

arq polls Redis about twice a second, which is ~170K commands a day. Upstash's free tier is 500K commands a month, so
it would run out in about four days. The deploy uses Northflank's Redis add-on (or Render's Key Value, 25 MB) instead.
Neither has a command cap, but both are small, which is why event TTLs and result lifetimes were cut.

### Q10. How do you keep users from burning the LLM free tier?

In layers:

1. Per-client rate limits on costly routes. Members are limited per member key; anonymous routes per IP.
2. A global `LLM_RUNS_PER_HOUR` cap and a per-trip hourly cap, enforced in the worker, where no client header can
   reach.
3. `max_tokens`, a timeout and bounded retries on every LLM call.
4. When the cap or Groq's own 429 is hit, the chat shows a clear "try again in a few minutes" instead of an error.

### Q11. Isn't `X-Forwarded-For` spoofable?

Yes. Render puts the client first, but a client can forge that entry, so IP limits are a speed bump. That's why
authenticated routes are keyed by the member's token (unforgeable), and the global LLM cap protects the quota no
matter what headers say.

### Q12. What bounds storage?

0.5 GB of Postgres and 1 GB of object storage. Every canvas drag is an itinerary version, so history keeps the last
50. Only the latest PDF per itinerary is stored. Photos are capped per trip (200) and in total (~1 GB). Uploads
past the cap get HTTP 507.

---

## Part 3. Agents and LLMs

### Q13. Why multiple agents instead of one big prompt?

Separation of concerns with typed contracts. Each specialist has a narrow job, a narrow set of tools and a Pydantic
output schema, so it can be tested and retried on its own. A validator can route a failure back to the agent that
caused it. Variants run in parallel with LangGraph `Send`.

### Q14. How do you stop the LLM from producing impossible schedules?

It doesn't compute them. The LLM picks and orders stops; deterministic code computes times from real routing,
opening hours and meal windows, picks the travel mode for each leg by scoring time against cost, and a validator
checks budget, hours, overlaps and feasibility. Up to two fix rounds go back to the responsible agent.

### Q15. How do group preferences become one plan?

Hard constraints are merged by code: the lowest budget cap, the intersection of dates, and the union of dietary and
mobility needs. Soft preferences are weighted and handed to the aggregator, which writes 2–3 variant briefs that
trade off against each other. Conflicts code can't resolve (no shared dates) go back to the group as a question.

### Q16. How do you evaluate it?

Golden trips (`evals/golden_trips.yaml`) run the full graph against the live LLM and live map services. Each case is
scored on captured constraints (cities, travellers, budget, dietary), must-visits actually scheduled, and zero
validator errors. They run weekly and on demand in GitHub Actions because each run spends real quota. Offline unit
tests use fake tools and a fake LLM.

### Q17. Why Groq and open-weight models?

They're free at demo scale, fast, and support JSON-schema structured output. Agents depend on a one-method `LLM`
protocol, so swapping providers or faking the LLM in tests touches nothing else.

### Q18. How is it observed?

Langfuse traces each agent graph run (one session per trip) when its keys are set; the Hobby tier is free. Runs also
record status, error, latency and token counts in Postgres.

---

## Part 4. Backend and data

### Q19. Why a queue between the API and the agents?

Plans take 30–90 seconds, and webhooks (Telegram) must answer within seconds. The API stores the message, enqueues an
arq job, and returns. Progress streams back over SSE from a Redis list per run, replayable from any offset, so
reconnects and multiple API instances just work.

### Q20. How do concurrent canvas edits work?

Edits are typed patch operations applied with compare-and-swap on the itinerary version, under a row lock. A stale
writer gets 409 plus the latest version. History is append-only (bounded), so undo means restoring an earlier version
as a new one.

### Q21. How are migrations run safely on deploy?

Alembic runs at API startup inside a Postgres advisory lock, so instances booting together don't race. A
pre-Alembic database made by `create_all` is detected and stamped. A test checks that the migrations produce exactly
the models' schema.

### Q22. How do chat platforms plug in?

Each adapter normalises inbound events to one `ChatEvent` and renders one outbound message type (text, quick
replies, polls, files). Webhooks are idempotent on platform message ids. Discord needs a persistent gateway
connection, so a small relay forwards mentions and DMs to the API. iMessage has no bot API, so it goes through a
self-hosted BlueBubbles server.

### Q23. How are photos kept private?

Photos are private to the trip and served by short-lived signed URLs. The worker strips all metadata from the copies
it serves, deletes the original (which has exact GPS) after processing, and rounds unmatched GPS to about 100 m.
Chat-app downloads are size-capped while streaming.

---

## Part 5. Frontend and maps

### Q24. How do you get 3D maps without Google?

OpenFreeMap vector tiles, with `fill-extrusion` on each building's OSM height, plus Mapterhorn terrain. Landmarks
with an openly licensed model in the OSM 3D Model Repository are loaded as glTF through Three.js (`maplibre-gl-three`)
and placed at true ground elevation. Licences and authors are credited in the UI and the PDF.

### Q25. Why render PDFs from the web page instead of a PDF library?

One template: the PDF can't drift from what users see. The cost is a headless Chromium on the server, which is
exactly what made memory the main problem (Part 1).

---

## Part 6. Trade-offs and what's next

### Q26. What would you change with a budget?

- Separate API and worker services.
- Maps back in PDFs.
- Redis with persistence, so queued jobs survive restarts.
- The PDF cache in object storage rather than per-instance memory.
- A memory-regression job in CI.

### Q27. What's the weakest part today?

- The free instance sleeps after 15 idle minutes. Telegram retries webhooks, but the first message after a sleep
  waits about a minute.
- The Discord relay only listens while the instance is awake.
- Concierge LLM calls outside the graph aren't traced yet.

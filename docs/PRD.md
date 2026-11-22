# Wayfare — Product Requirements Document

| | |
|---|---|
| Status | Draft v1 · 2026-11-21 |
| Owner | Mallank Gogri |
| Stack | Next.js · TypeScript · Tailwind · FastAPI · LangGraph · Groq (open-weight LLMs) · Postgres · Redis |
| Channels | Web chat · Telegram · Discord · iMessage |
| Architecture | [ARCHITECTURE.md](ARCHITECTURE.md) |

---

## 1. Problem

Trip planning is fragmented. Solo travellers juggle flight sites, hotel sites, maps and blogs. Groups are worse: preferences get scattered across a chat thread, nobody owns the spreadsheet, and the trip stalls.

**Wayfare** is a multi-agent travel planner you talk to like a friend. Ask it in a chat, or add it to your group chat. It collects everyone's preferences and returns timed, budget-checked, day-by-day itineraries (2–3 alternatives for groups) that people vote on.

## 2. Goals and non-goals

**Goals**
1. One conversational agent (the **Concierge**) is the only thing users talk to. Specialist agents work behind it.
2. Itineraries go down to the hour: *09:00 Belém Tower → 10:45 Pastéis de Belém → 12:30 lunch at Time Out Market…*, with travel time between stops.
3. Real data: live flight and hotel prices, real opening hours, real transit times.
4. Group-native: it works inside Telegram, Discord and iMessage group chats and produces **2–3 variants** plus a vote.
5. Deployable and observable, held to production quality: queue-backed, resumable, traced, eval-gated.

**Non-goals (v1)**
- Real booking or payments. Agents **search, price and deep-link** only.
- Visas, insurance, loyalty programmes, live in-trip rebooking.
- WhatsApp (the Cloud API's group support is limited; the adapter interface makes it a later add).

## 3. Users

| Persona | Context | Needs |
|---|---|---|
| **Solo planner** | Web chat | Fast, detailed plan; can say "surprise me" |
| **Friend group (3–8)** | Telegram / Discord / iMessage group | Fair merge of conflicting prefs, easy voting |
| **Organiser** | Same group | Starts the trip, nudges members, triggers planning |

## 4. User stories

| # | Story | Acceptance |
|---|---|---|
| U1 | As a user I tell the agent destination(s), dates or length, budget, comfort tier (budget / mid / luxury), pace, interests and must-visits, and get a timed day-by-day itinerary. | Every day has timed slots, travel legs between them, meals, hotel and a daily cost subtotal. |
| U2 | If I'm unsure, the agent **suggests** destinations, trip length and a realistic budget range. | Suggestions come with a one-line reason each and a cost range. |
| U3 | I can name specific places or restaurants; the agent includes them and adds popular picks labelled *suggested*. | 100% of feasible must-visits are included; an infeasible one (closed that day) gets an explanation. |
| U4 | Multi-city and multi-country trips. | The agent picks the city order, nights per city and inter-city legs (flight / train / bus) with prices. |
| U5 | In a group chat, each member states preferences in plain language; on `plan`, the bot posts 2–3 variant cards and a poll. | Variants differ meaningfully (cost, pace or focus); every variant respects all hard constraints. |
| U6 | I can refine conversationally ("swap day 3 dinner for sushi", "make day 2 slower"). | Only affected nodes re-run; unchanged days stay identical. |
| U7 | I can open any itinerary on the web: timeline, map with each day's route, cost breakdown, share link. | Link works without login (signed, read-only). |

## 5. Experience

### 5.1 Interactive chat, not forms
There are **no intake forms or modals**. The entire experience is a conversation. The web app is a streaming chat where the agent renders **interactive components inline** (generative UI):

| Agent emits (typed block) | Web renders | Telegram / Discord / iMessage render |
|---|---|---|
| `quick_replies` | Tappable chips ("Budget", "Mid", "Luxury") | Inline keyboard / buttons / numbered options |
| `destination_suggestions` | Swipeable cards with photo, cost range | Text list + buttons |
| `variant_cards` | Side-by-side compare cards | Rich card per variant + native poll |
| `day_timeline` | Interactive timeline + map; drag to reorder → triggers refine | Formatted text + "Open on web" link |
| `cost_breakdown` | Expandable table / donut chart | Text summary |
| `progress` | Live agent-step indicator ("✈️ checking flights…") | Edited status message |

The web chat uses the Vercel AI SDK `useChat` against FastAPI, which speaks the AI SDK UI message stream protocol over SSE. Typed blocks map to React components.

### 5.2 Sample group conversation (Telegram)
```
Alice:  /newtrip Lisbon and Porto, March 10–16
Bot:    Trip started 🧳 Lisbon + Porto, 6 nights. Everyone: tell me your budget,
        vibe and any must-dos. Say "@Wayfare plan" when ready.
Alice:  @Wayfare €900 max, foodie, slow mornings, must eat at Cervejaria Ramiro
Bob:    @Wayfare up to €1200, nightlife, no hostels
Chen:   @Wayfare vegetarian, want a day trip to Sintra
Alice:  @Wayfare plan
Bot:    Planning for 3… ✈️ flights ✓ 🏨 hotels ✓ 🗓 days ✓ ✅ checked
Bot:    [Card] 💸 Budget-smart — €840 pp · 4 Lisbon / 2 Porto · train LIS→OPO €25
        [Card] ⚖️ Balanced — €960 pp · Sintra day trip · Bairro Alto night
        [Card] ✨ Splurge — €1,150 pp · boutique hotels · Douro valley cruise
        [Poll] Which one? ○ Budget-smart ○ Balanced ○ Splurge
Bot:    Balanced wins 🎉 → wayfare.app/t/8f2k…  (reply "refine …" to tweak)
```
The Budget-smart and Balanced variants stay under Alice's €900 cap. Splurge is labelled **"exceeds Alice's cap by €250"**, because a variant that breaks a hard constraint is only shown when it is clearly flagged.

## 6. Functional requirements

### 6.1 Agents

| Agent | Responsibility | Tools | Model (Groq) |
|---|---|---|---|
| **Concierge** | The only user-facing agent. Slot-filling intake, suggestions, explanations, refine routing. | trip state, `suggest_destinations` | `openai/gpt-oss-120b` |
| **Group Aggregator** | Parses each member's free text → `MemberPrefs`; merges into hard constraints + weighted soft prefs; writes 2–3 variant briefs. | — (LLM + deterministic merge) | `openai/gpt-oss-120b` |
| **Route Planner** | City order, nights per city, day allocation, inter-city legs. | Routes API | `openai/gpt-oss-120b` |
| **Transport Agent** | Flights + trains/buses; picks options by price/duration/time-of-day; builds deep links. | Duffel offer requests, Routes (transit) | `openai/gpt-oss-20b` |
| **Lodging Agent** | Hotels per city by tier, rating, and proximity to that city's activity clusters. | LiteAPI rates, Places | `openai/gpt-oss-20b` |
| **Day Planner** | *What* each day holds: attractions, restaurants (dietary-aware), must-visits pinned, geo-clustered, weather-aware (indoor on rain days). | Places search/details, Open-Meteo | `openai/gpt-oss-120b` |
| **Scheduler** | *When*: hour-by-hour timeline. The LLM orders stops; code computes times from the Routes matrix, opening hours, typical visit durations and meal windows. | Routes matrix | `openai/gpt-oss-20b` + solver |
| **Validator / Critic** | Deterministic checks, then an LLM critique; routes each failure back to the agent that owns it (max 2 loops). | pure Python | `openai/gpt-oss-20b` |

**Model policy:** only open-weight models, served by Groq through its OpenAI-compatible API (`langchain-groq`). Model IDs come from env (`MODEL_LARGE`, `MODEL_SMALL`), so models can be swapped or self-hosted on vLLM/Ollama via `LLM_BASE_URL` without code changes. Inbound user text is first screened with `meta-llama/llama-prompt-guard-2-86m`.

### 6.2 Typed hand-offs
Agents exchange **Pydantic models via JSON-schema structured output**, never free text:

```python
class MemberPrefs(BaseModel):
    user_id: str
    budget_max: Money | None
    comfort: Literal["budget", "mid", "luxury"] | None
    pace: Literal["relaxed", "balanced", "packed"] | None
    interests: list[str]
    dietary: list[str]
    must_visit: list[PlaceRef]
    avoid: list[str]

class TripBrief(BaseModel):            # one per variant
    label: str                          # "Balanced"
    destinations: list[str]
    start: date; end: date
    travellers: int
    origin: str                         # IATA or city
    budget_pp: Money                    # hard cap
    comfort: Literal["budget", "mid", "luxury"]
    pace: Literal["relaxed", "balanced", "packed"]
    weights: dict[str, float]           # interest → weight
    must_visit: list[PlaceRef]
    hard_constraints: list[str]         # "vegetarian", "no hostels"
    rationale: str

class Slot(BaseModel):
    start: time; end: time
    kind: Literal["activity", "meal", "transit", "lodging", "free"]
    place: PlaceRef | None
    cost: Money | None
    source: Literal["must_visit", "suggested", "system"]
    notes: str | None

class Day(BaseModel):
    date: date; city: str
    slots: list[Slot]
    weather: WeatherSummary | None
    subtotal: Money

class Itinerary(BaseModel):
    brief: TripBrief
    transport: list[Leg]               # with price, provider, deep_link
    lodging: list[Stay]
    days: list[Day]
    total_pp: Money
    validation: ValidationReport
```

### 6.3 Group aggregation rules
- **Budget:** the hard cap is the *minimum* stated budget. A variant may exceed it only with an explicit per-member flag.
- **Dates:** the intersection of availabilities. If it is empty, the Concierge asks the group before planning.
- **Dietary / mobility / "no X":** hard constraints that apply to every variant.
- **Interests:** each member's weights are normalised and summed. Variant briefs deliberately skew toward different clusters (e.g. food-heavy vs nightlife-heavy) so the choice is real.
- **Quorum:** planning can start once ≥ 2 members have given preferences or the organiser says `plan`.

### 6.4 Validator checks (deterministic)
1. Total ≤ budget cap (with FX normalised).
2. No overlapping slots; every gap between places ≥ the Routes ETA plus a buffer.
3. Every activity falls inside the place's opening hours on that weekday.
4. Must-visit coverage (or an explicit infeasibility note).
5. Pace limits: max activities per day for relaxed / balanced / packed.
6. Hotel check-in/out aligned with transport arrival/departure.

### 6.5 Channels

| Channel | Integration | Group support | Notes |
|---|---|---|---|
| **Web** | Next.js chat (AI SDK) + REST/SSE | Shared trip room via invite link | Primary rich UI |
| **Telegram** | Bot API webhooks (`X-Telegram-Bot-Api-Secret-Token`) | Yes; privacy mode **on** (sees commands, mentions, replies) | Native polls, inline keyboards, message edits for progress |
| **Discord** | `discord.py` gateway service + slash commands | Yes; mentions + slash commands, no privileged Message Content intent | Buttons, embeds, native polls |
| **iMessage** | **BlueBubbles** server on an always-on Mac (REST + webhooks) | Yes; group chats | No official Apple bot API exists. BlueBubbles is self-hosted; Apple Messages for Business needs a registered business, so it's out of scope. Polls are rendered as numbered replies ("reply 1, 2 or 3"). |

All channels implement one interface:
```python
class ChannelAdapter(Protocol):
    def parse(self, raw: dict) -> ChatEvent | None: ...
    async def send(self, chat_id: str, msg: OutboundMessage) -> str: ...      # returns message id
    async def edit(self, chat_id: str, message_id: str, msg: OutboundMessage) -> None: ...
    async def poll(self, chat_id: str, question: str, options: list[str]) -> str: ...
```
Each adapter degrades rich blocks to what its platform supports (§5.1 table).

**Commands (all channels):** `newtrip`, `prefs`, `plan`, `status`, `refine`, `vote`, `help`. Natural-language mentions work everywhere.

## 7. Data model

| Table | Key columns |
|---|---|
| `users` | id, display_name |
| `identities` | user_id, channel (`web`/`telegram`/`discord`/`imessage`), external_id, UNIQUE(channel, external_id) |
| `trips` | id, owner_id, channel, chat_id, status, destinations jsonb, date_from, date_to |
| `trip_members` | trip_id, user_id, role |
| `preferences` | trip_id, user_id, raw_text, parsed jsonb, updated_at |
| `plan_runs` | id, trip_id, thread_id, status, cost_usd, tokens, latency_ms, error |
| `itinerary_variants` | id, run_id, label, itinerary jsonb, total_pp, validation jsonb |
| `votes` | variant_id, user_id, UNIQUE(run, user) |
| `processed_events` | channel, event_id, PK(channel, event_id) for idempotency |

LangGraph state lives in `langgraph-checkpoint-postgres` tables, keyed by `thread_id = trip_id:run_id`. Migrations use Alembic.

## 8. API

| Method | Path | Purpose |
|---|---|---|
| POST | `/chat` | Web chat turn (AI SDK stream protocol, SSE) |
| POST | `/trips` | Create trip |
| POST | `/trips/{id}/members` | Join via invite token |
| POST | `/trips/{id}/preferences` | Add/update my prefs |
| POST | `/trips/{id}/runs` | Start a planning run → `run_id` |
| GET | `/runs/{id}/events` | SSE progress stream |
| GET | `/trips/{id}/variants` | List variants |
| POST | `/variants/{id}/vote` | Vote |
| POST | `/variants/{id}/refine` | Natural-language refinement |
| GET | `/share/{token}` | Signed read-only itinerary |
| POST | `/webhooks/telegram` · `/webhooks/imessage` | Channel ingress |

The Discord ingress is the `discord-gateway` service, which posts `ChatEvent`s onto the same queue.

## 9. Non-functional requirements

| Area | Requirement |
|---|---|
| **Latency** | Webhook ack < 1 s. First progress event < 3 s. p50 full 3-variant plan < 60 s (Groq at ~500–1000 tok/s makes this realistic). |
| **Reliability** | Provider calls: timeout + 3 retries with backoff (tenacity), circuit-break per provider. When a provider fails, the agent uses a flagged estimate instead of failing the run. Runs resume from checkpoint after a worker crash. |
| **Idempotency** | `processed_events(channel, event_id)` dedupes platform retries. |
| **Cost** | Per-run token budget (hard stop). Small model for tool-heavy agents. Redis cache: flights 15 min, hotels 1 h, places 7 d. Target < $0.03 LLM cost per 3-variant run. |
| **Security** | Webhook signature/secret checks on every channel. Web auth via Telegram Login / Discord OAuth / email magic link. Signed share tokens. Per-user and per-chat rate limits. Secrets in Secret Manager. Prompt Guard on inbound text. User text is passed as data, never concatenated into system prompts. Tools are read-only. |
| **Privacy** | Bots only see mentions and commands. Preferences are stored per trip; `/forget` deletes a member's data. |
| **Observability** | Langfuse traces (agent → tool spans), structured JSON logs with run_id, `plan_runs` cost/latency, a dashboard of p50/p95 and validator failure rate. |
| **Quality** | Golden eval set gates CI (§10). |

## 10. Evaluation

`evals/golden_trips.yaml` holds about 20 scenarios: solo city break, luxury couple, 6-friend budget group with conflicting budgets, multi-country Europe rail trip, vegetarian + mobility constraints, rainy-week weather, impossible request (Paris → Tokyo day trip).

| Metric | Target |
|---|---|
| Hard-constraint violations (validator) | 0 |
| Must-visit inclusion | ≥ 95% (feasible ones) |
| Variant distinctness (pairwise slot overlap) | ≤ 60% |
| LLM-judge rubric (relevance, pacing, preference coverage; 1–5) | ≥ 4.0 avg |
| p50 latency | < 60 s |

Evals run in CI with provider responses recorded as fixtures (deterministic), plus a nightly run against live providers.

## 11. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Web | Next.js (App Router), TypeScript, Tailwind, shadcn/ui, Vercel AI SDK, Google Maps JS | Streaming generative-UI chat |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic | Async, typed, native SSE |
| Agents | LangGraph + `langchain-groq` | Explicit graph, `Send` fan-out, checkpoints, interrupts |
| LLMs | Groq: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, Llama Prompt Guard 2 | Open-weight, very fast, cheap; self-hostable |
| Queue / cache | Redis (Upstash) + arq | Async jobs, pub/sub for progress |
| DB | Postgres (Neon) | Relational + JSONB + checkpoints |
| Providers | Duffel (flights), LiteAPI (hotels), Google Places API (New) + Routes API, Open-Meteo, Frankfurter | Amadeus Self-Service was shut down on 17 Jul 2026 |
| Channels | Telegram Bot API, discord.py, BlueBubbles | |
| Infra | Docker, Cloud Run (api, worker, discord-gateway), Vercel (web), GitHub Actions | Scale-to-zero, cheap |
| Observability | Langfuse, structured logs | |

## 12. Repository layout

```
apps/web/                 Next.js chat + trip views
services/api/             FastAPI: routers/, adapters/{telegram,discord,imessage}.py, db/, auth/
services/agents/          LangGraph: graph.py, nodes/, tools/, schemas.py, validator.py, llm.py
services/discord_gateway/ discord.py bridge → queue
evals/                    golden_trips.yaml, fixtures/, run.py
docs/                     PRD.md, ARCHITECTURE.md
docker-compose.yml        postgres, redis, api, worker
.github/workflows/ci.yml
```

## 13. Milestones

| Milestone | Scope | Exit criteria |
|---|---|---|
| **M1 Core planner** | Schemas, LLM client (Groq), tools (Places, Routes, Duffel, LiteAPI, weather, FX), single-variant graph, validator, eval harness, CLI | `python -m agents.cli "4 days Tokyo, mid, food"` prints a valid itinerary; evals pass |
| **M2 API + web chat** | FastAPI, Postgres, arq worker, SSE, Next.js generative-UI chat, timeline + map, share links | A full solo flow in the browser |
| **M3 Groups + channels** | Aggregator, 3-variant fan-out, refine routing, Telegram → Discord → iMessage adapters, polls/votes | The §5.2 conversation works on all three |
| **M4 Hardening + deploy** | Langfuse, rate limits, caching, CI evals, Cloud Run + Vercel, demo video | Public demo URL; CI green |

## 14. Risks

| Risk | Mitigation |
|---|---|
| Provider APIs change or close (as Amadeus did) | Each provider sits behind a tool interface, with recorded fixtures and estimate fallbacks |
| iMessage depends on a self-hosted Mac + BlueBubbles | Isolated adapter, documented setup, feature-flagged; a managed relay (e.g. Sendblue) can replace it behind the same adapter |
| Open-weight models are weaker at long structured output | Small typed steps, JSON-schema output, deterministic validator + repair loop |
| Groq model deprecations | Model IDs live in env; a nightly eval catches regressions |
| Group spam / abuse | Mentions-only, rate limits, organiser-only `plan` option |

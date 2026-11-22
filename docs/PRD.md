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
6. **Canvas:** the itinerary lives in a side canvas next to the chat (like Claude's artifacts). The agent writes into it, and people edit it directly, live.
7. **Day map:** pick a day and see every stop and the actual path between them, with each leg's mode (walk / bus / metro / train / taxi) chosen for time *and* budget.
8. **Rooms:** web chat rooms joined by a short code. Friends plan together with the agent and co-edit one canvas.
9. **Scrapbook:** after (or during) the trip, people pin photos on a photorealistic 3D map. Tap a landmark to see everyone's photos from it.
10. **PDF export:** any itinerary, from any surface, exports to a polished PDF.
6. A **Claude-style canvas**: the itinerary lives in a side panel next to the chat, where people and the agent edit the same document.
7. **Day-by-day maps** showing the exact route, travel mode and cost of every leg, picked by an optimiser that respects the budget.
8. **Web rooms** with join codes, so a group can plan together without any chat app.
9. A **3D travel scrapbook**: photos pinned on a photorealistic 3D map of the places visited.
10. **PDF export** of any itinerary from any channel.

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
| U8 | As the agent plans, the itinerary appears in a **canvas** beside the chat; I can edit it in place (drag to reorder, change times, delete, add a stop, rename, add notes). | Edits appear for everyone in < 300 ms; times and travel legs recompute; any rule my edit breaks shows as an inline warning (not a block). |
| U9 | I pick a day and the **map** shows that day's stops in order, with the route drawn leg by leg, coloured by mode, with time and cost per leg. | Every leg has a mode, duration, cost and polyline. Mode choice respects the budget tier (e.g. budget → walk/metro, luxury → taxi when it saves > 15 min). |
| U10 | I create a **room** on the web and get a code (e.g. `LIS-7QK2`); friends join with it, everyone chats with each other and the agent, and we co-edit one itinerary. | Join works with just a code + display name; presence and typing indicators; the agent answers only when @-mentioned or asked to plan. |
| U11 | I **export any itinerary to PDF**: from the canvas, a room, a share link, or `/export` in Telegram / Discord / iMessage. | PDF has a cover, overview map, one page per day (timeline + day map + leg directions), cost table and booking links. In chat channels it arrives as a file. |
| U12 | I upload photos to the trip **scrapbook**; they pin themselves on a **3D map** where they were taken. Tapping a landmark (e.g. the Taj Mahal, shown in photorealistic 3D) opens a popover with everyone's photos from there. | GPS is read from EXIF, or I drop a pin manually. Photos snap to the nearest itinerary place within 150 m. Location data is removed from publicly shared images. |
| U8 | The itinerary opens in a **canvas** beside the chat, and I can edit it in place: change a time, drag to reorder, delete a stop, add a place. | Edits save instantly, travel times recompute, and any rule broken (e.g. "museum closed at 18:00") shows inline within 1 s. |
| U9 | I pick a day and see it on a **map**: numbered stops, the path between them, and whether each leg is a walk, bus, metro or taxi, with time and cost. | Every leg shows mode, duration, cost and (for transit) line and departure; modes respect the budget and pace. |
| U10 | On the web I **create a room**, get a code like `K7P-2QX`, share it, and friends join with just the code. We chat, the agent joins in, and we all edit the same trip plan live. | Joining needs only a code + display name; edits and messages appear for everyone in < 500 ms. |
| U11 | I can **export any itinerary or trip plan to PDF**, from the web or by typing `export` in Telegram, Discord or iMessage. | The PDF matches the web layout: day pages, maps, costs, links (clickable), booking notes. |
| U12 | During and after the trip I add **photos to a scrapbook**. Each lands on a 3D map at the place it was taken; tapping a landmark (e.g. the Taj Mahal in 3D) shows everyone's photos from there. | Photos with GPS data are placed automatically; others can be pinned by hand; tapping a pin opens a popover gallery. |

## 5. Experience

### 5.1 Interactive chat, not forms
There are **no intake forms or modals**. The entire experience is a conversation. The web app is a streaming chat where the agent renders **interactive components inline** (generative UI):

| Agent emits (typed block) | Web renders | Telegram / Discord / iMessage render |
|---|---|---|
| `quick_replies` | Tappable chips ("Budget", "Mid", "Luxury") | Inline keyboard / buttons / numbered options |
| `destination_suggestions` | Swipeable cards with photo, cost range | Text list + buttons |
| `variant_cards` | Side-by-side compare cards | Rich card per variant + native poll |
| `itinerary` | Opens / updates the **canvas** (§6.7) | Formatted day summary + "Open on web" link + PDF |
| `day_map` | Interactive day map with routed legs (§6.8) | Static map image of the day's route |
| `cost_breakdown` | Expandable table / donut chart | Text summary |
| `progress` | Live agent-step indicator ("✈️ checking flights…") | Edited status message |

The web chat uses the Vercel AI SDK `useChat` against FastAPI, which speaks the AI SDK UI message stream protocol over SSE. Typed blocks map to React components.

### 5.2 Web layout
```
┌──────────────── Chat ────────────────┬──────────────────── Canvas ────────────────────┐
│ Alice: can we fit Sintra in?         │ [Overview] [Day 1] [Day 2] [Day 3] … [Map] [PDF]│
│ Wayfare: Done: moved Sintra to       │ Day 3 · Thu 12 Mar · Sintra   ☀ 19°   €74 pp    │
│   Day 3, Pena Palace at 09:30 ✓      │ 08:15  🚆 Train Rossio → Sintra · 40 min · €2.40 │
│   [chips: Make it slower] [Undo]     │ 09:30  🏰 Pena Palace · 2h · €20 · book ahead ✎  │
│ Bob: 👍                               │ 11:45  🚶 Walk 18 min → Moorish Castle           │
│ ┌──────────────────────────────────┐ │ 12:30  🍽 Tascantiga · vegetarian ok · €15    ⋮  │
│ │ Message room or @Wayfare…        │ │  ──────────── Day map ────────────               │
│ └──────────────────────────────────┘ │  [3D map: numbered stops + coloured route legs]  │
└──────────────────────────────────────┴─────────────────────────────────────────────────┘
```
Solo users get the same layout. In a room, the chat is shared and the canvas is co-edited. On mobile the canvas becomes a bottom sheet.

### 5.3 Sample group conversation (Telegram)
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

### 5.4 Itinerary canvas (Claude-style)
The web layout is **chat on the left, canvas on the right**, like Claude's canvas. When the agent produces or changes an itinerary, the canvas opens and updates in place instead of dumping a wall of text into the chat.

**Canvas tabs:** `Timeline` · `Map` · `Costs` · `Trip doc` · `Scrapbook`

**Direct editing (no forms):**
- Click a time or title to edit it inline. Drag a slot to reorder it or move it to another day.
- `+` between slots opens place search inline (Places Autocomplete) to add a stop.
- Delete with a hover action. Undo / redo with ⌘Z / ⇧⌘Z.
- **Lock** a slot (🔒) so the agent never moves it during a refine.
- Highlight any slot and "Ask Wayfare" for an agent change scoped to it ("find a cheaper lunch near here").
- The **Trip doc** tab is a rich-text document (Tiptap) the group writes together: notes, packing list, who pays for what, plus an embedded live itinerary block.

**One edit pipeline:** human edits and agent edits are the same thing, a JSON **patch op** (`move_slot`, `update_slot`, `add_slot`, `remove_slot`, `lock_slot`) against a versioned itinerary.
1. The client applies the op optimistically.
2. The server checks `base_version`, applies it, recomputes affected travel legs (Routes API) and runs the **deterministic validator only** (no LLM, < 1 s).
3. Warnings render inline on the slot ("⚠ arrives 18:20, closes 18:00"), each with a **Fix with Wayfare** button that hands the problem to the agent.
4. Each accepted op creates an `itinerary_versions` row, which gives history, undo and "restore this version".

### 5.5 Day-by-day route map
Pick a day chip (`Day 1 · Lisbon`, `Day 2 · Sintra`…) and the map shows:
- Numbered markers in visit order, with the hotel as start/end, and a photo + time on hover.
- **One polyline per leg, styled by mode:** walking = dotted, metro/bus/tram = solid in the line's colour, taxi/ride-hail = dashed, train = thick.
- A **leg card** for each hop: mode, duration, distance, cost, and for transit the line name, boarding stop, departure time and number of stops.
- The timeline and map are linked: hovering a slot highlights its marker and legs; clicking a marker scrolls the timeline.
- A day summary: total walking km, total transit cost, total time moving.
- A 2D / 3D toggle (3D uses the same photorealistic map as the scrapbook).

**Leg mode optimiser (deterministic, in the Scheduler):** for each consecutive pair of stops it fetches candidate routes for `WALK`, `TRANSIT` and `DRIVE` (taxi estimate) from the Routes API, then picks the lowest score:

```
score = duration_min × value_of_time(comfort) + cost × 1.0 + penalties
```
- `value_of_time`: budget = low (prefers walking and transit), mid = medium, luxury = high (taxi is fine).
- Penalties: walking beyond the pace limit (relaxed 15 min, balanced 25 min, packed 35 min), walking after dark or in rain (Open-Meteo), too many transfers, or exceeding the day's remaining transport budget.
- Transit fares come from the Routes API where available; taxi cost from a per-city fare table; both are labelled *estimate* when not from a live source.

The result is stored on each `Leg`, so the map, PDF and chat all show the same route.

### 5.6 Web rooms (join by code)
A web-native group chat for people who don't share a chat app.
- **Create room** → a 6-character code (`K7P-2QX`, no ambiguous characters) + invite link + QR code.
- **Join** with code + display name; no account needed (guest session, upgradeable later). Max 12 members.
- The room has realtime chat with presence and typing indicators. Members talk to each other and mention `@wayfare` to involve the agent, exactly like in Telegram.
- The room's canvas is **shared and live**: everyone sees edits, cursors and agent progress in real time.
- The owner can rotate the code, remove members or lock the room. Codes expire after 30 days of inactivity.
- Join attempts are rate-limited per IP (code-guessing protection: 32⁶ ≈ 1 billion codes, plus a 10-attempts/min limit).

**Realtime transport:** FastAPI WebSockets, fanned out across instances with Redis pub/sub. Concurrent canvas edits use per-slot optimistic concurrency: ops on different slots merge; a stale op on the same slot is rejected and the client rebases. The Trip doc uses Yjs (CRDT) over the same socket, because free-form text needs character-level merging.

### 5.7 3D travel scrapbook
- **Add photos** from the web (drag-and-drop, multi-upload) or by **sending photos to the bot** in Telegram / Discord / iMessage. They attach to the active trip.
- The worker reads EXIF GPS + timestamp, then matches each photo to the nearest itinerary stop (within 150 m and the slot's time window), falling back to Places Nearby Search. Photos without GPS go to an "unplaced" tray where users drop them on the map.
- **The map** is Google's photorealistic 3D map (`Map3DElement`): landmarks like the Taj Mahal, Colosseum or Eiffel Tower render as real 3D models.
  - Every place with photos gets a `Marker3DInteractiveElement` showing a thumbnail and a photo count.
  - Tapping it opens a `PopoverElement` gallery: all photos from that place, who added them, when, and captions. Swipe through, or open full-screen.
  - **Fly-through**: "Replay trip" animates the camera stop to stop, day by day, along the travelled route (`Polyline3DElement`).
  - Where Google has no 3D coverage, it falls back to satellite with terrain.
- Two levels: a **trip scrapbook** (shared with trip members) and **My travel map** (every place a user has been, across all trips).
- Scrapbooks export to PDF as well (a photo-book layout with a map per day).

### 5.8 PDF export
- Available for itineraries, trip docs and scrapbooks, from the canvas (`Export → PDF`), from rooms, and from chat channels (`export` → the bot replies with the PDF file).
- **One template:** the PDF is the same React page as the web share view with a print stylesheet, rendered by headless Chromium (Playwright `page.pdf()`) in the worker. Web and PDF can't drift apart.
- Contents: cover (trip, dates, travellers, total cost), one page per day (timeline, a static map of the day's route, leg details, booking links as clickable URLs and QR codes), cost breakdown, hotel and transport summary, and the trip doc notes.
- PDFs are cached in object storage per `itinerary_version`, so a repeat export is instant.

### 5.9 Itinerary detail level
Every slot carries enough to travel without opening another app:

| Field | Example |
|---|---|
| Time window + duration | 09:00–10:30 (1 h 30) |
| Place, address, map link | Jerónimos Monastery, Praça do Império |
| Why it's here | "Must-visit (Chen) · top-rated Manueline architecture" |
| Cost per person | €12 (live) / ~€15 (estimate) |
| Booking | Ticket link, reservation link, "book 2 days ahead" |
| Opening hours that day | Tue 09:30–18:00 |
| Practical tips | "Free first Sunday · queue 40 min after 10:00 · shoulders covered" |
| Dietary fit (meals) | Vegetarian options ✓ |
| Next leg | 🚋 Tram 15E, 12 min, €3.10, departs 10:42 from Belém |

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

class PlaceRef(BaseModel):
    place_id: str                       # Google Place ID
    name: str; address: str
    lat: float; lng: float
    rating: float | None; price_level: int | None
    opening_hours: list[str]            # for the slot's weekday
    website: str | None; maps_url: str
    photo_ref: str | None

class Leg(BaseModel):                   # movement between two slots (or cities)
    mode: Literal["walk", "transit", "bus", "metro", "train", "drive", "taxi", "ferry", "flight"]
    depart: datetime; arrive: datetime
    duration_min: int; distance_m: int
    cost: Money | None                  # fare / taxi estimate / ticket
    polyline: str                       # encoded, drawn on the day map
    steps: list[str]                    # "Take Line 3 (Blue) 4 stops to Baixa-Chiado"
    provider: str | None                # "CP", "Duffel/TAP", "Uber est."
    deep_link: str | None
    why: str                            # "walk: 12 min, saves €9 vs taxi"

class Slot(BaseModel):
    id: str                             # stable, used by canvas ops
    start: time; end: time
    kind: Literal["activity", "meal", "lodging", "free"]
    place: PlaceRef | None
    cost: Money | None                  # ticket / avg meal price
    source: Literal["must_visit", "suggested", "user_edit", "system"]
    description: str                    # 1–2 lines: what it is, why it was picked
    tips: list[str]                     # "book online, skip the 40-min queue"
    booking: str | None                 # booking/ticket link
    rain_alternative: PlaceRef | None
    leg_in: Leg | None                  # how you get here from the previous slot
    locked: bool = False                # user-pinned: agents won't move it
    notes: str | None                   # free-form, user-editable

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
| **Web** | Next.js chat (AI SDK) + REST/SSE + WebSockets | Rooms joined by code (§5.6) | Primary rich UI: canvas, maps, scrapbook |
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

**Commands (all channels):** `newtrip`, `prefs`, `plan`, `status`, `refine`, `vote`, `export`, `help`. Natural-language mentions work everywhere.

### 6.6 Web chat rooms
- **Create:** anyone can create a room → gets a code like `LIS-7QK2`: a destination hint plus 4 chars from a 31-char alphabet with no look-alikes (no 0/O/1/I/L). The code is the invite.
- **Join:** code + display name. Joining without an account creates a guest identity, which can be upgraded later via magic link / Telegram / Discord login. Rooms can be locked by the owner; codes can be rotated.
- **Realtime:** one WebSocket per client (`/ws/rooms/{code}`). The API fans messages out through Redis pub/sub, so any API instance can serve any room. It carries chat messages, presence, typing, canvas ops and agent progress.
- **Agent in the room:** it replies when @-mentioned, on `/plan`, or when someone answers its question. Each member's messages feed the Group Aggregator exactly like a Telegram group (same `ChatEvent` path, `channel = "web_room"`).
- **The room's document:** each room owns one trip and its canvas, a shared itinerary everyone edits (§6.7) and exports (§6.10).
- **Limits:** 12 members per room, 1 msg/s per member, rooms expire after 90 days of inactivity (exported PDFs and scrapbook stay).

### 6.7 Canvas (live, editable itinerary)
The canvas is a structured editor bound to the `Itinerary` JSON. It is **not** free text, so every edit stays valid data the map, validator and PDF can use.

**Tabs:** Overview (route across cities, totals, hotels, flights) · one tab per day (timeline + day map) · Costs · Scrapbook (after the trip).

**Editing (all inline, no modals):** drag a slot to reorder or move it to another day; click a time to change it; click a title to swap the place (Places autocomplete); add a stop with the `+` between slots; delete; lock 🔒 (agents won't touch it); add notes. You can also select a slot and ask the agent ("find something cheaper here").

**Edit model: server-authoritative operations**
```
client ──op{type, slot_id, payload, base_rev}──▶ API ──▶ apply to latest rev (rebase if base_rev is stale)
                                                       ──▶ persist canvas_ops, bump rev
                                                       ──▶ broadcast {op, rev} to room
                                                       ──▶ enqueue recompute(day)
```
- Op types: `move_slot`, `update_slot`, `insert_slot`, `delete_slot`, `set_lock`, `replace_place`, `edit_notes`.
- **Concurrency:** ops target stable slot IDs, so two people editing different slots never conflict. Same-field conflicts resolve last-writer-wins at the server, and the losing client gets a toast. This is simpler and safer than a CRDT for structured data with a single server.
- **Agents use the same path.** The Concierge's refinements are emitted as ops (`author = agent`), so human and agent edits share one history, one undo stack and one broadcast channel. The agent never overwrites `locked` slots.
- **Recompute after edits:** the Scheduler's deterministic part re-times the affected day, re-routes changed legs (§6.8) and re-runs the validator. Violations appear as inline warnings ("⚠ Pena Palace closes at 18:00") with a one-click fix suggested by the agent.
- **History:** the `canvas_ops` log gives per-user undo/redo, a version timeline and "restore this version".

### 6.8 Day map and route optimisation
- **View:** choosing a day tab shows the day map: numbered stop markers in visit order, the route drawn leg by leg and coloured by mode (🚶 walk · 🚇 metro · 🚌 bus · 🚆 train · 🚕 taxi), and the hotel as start/end. Hovering a timeline slot highlights its leg; tapping a leg shows steps ("Line 28 tram, 6 stops, €3.10"). It toggles between 2D and 3D (same component as the scrapbook, §6.9).
- **Mode selection (per leg):** the Routes API `computeRoutes` is queried for WALK, TRANSIT and DRIVE (taxi = drive time × local fare model). Each option gets a score:
  `score = duration_min × time_weight + cost × cost_weight + penalties`
  - `time_weight` / `cost_weight` come from the comfort tier and remaining budget (budget tier weights cost heavily, luxury weights time).
  - Penalties cover walking > 25 min (or > 10 min for relaxed pace / mobility constraints), > 2 transfers, and late-night transit.
  - Hard rules: walk if < 800 m; never exceed the day's remaining budget.
  - The winning option's `why` is stored and shown ("metro: 9 min, €1.80; taxi saves 4 min for €11").
- **Day totals:** walking km, transit spend, time in transit, shown in the day header.
- Results are cached per (origin, destination, mode, hour bucket) for 24 h.

### 6.9 Digital scrapbook (3D photo map)
- **Map:** Google Maps JavaScript **3D Maps** (`<gmp-map-3d>`, photorealistic mode). Landmarks like the Taj Mahal or Colosseum render as real 3D meshes. Each photo cluster is a `Marker3DInteractiveElement` (place icon + photo count); tapping it opens a `PopoverElement` gallery with photos, uploader, time and caption. Swipe opens a full-screen lightbox.
- **Fallback:** where Google has no photorealistic coverage, or on low-end devices, it falls back to the 2D map with the same markers, decided per region by a coverage check. OpenStreetMap + MapLibre is the documented fallback only; it has no photoreal landmarks.
- **Upload:** multi-select from phone or desktop. The browser reads EXIF (GPS, time) with `exifr`, makes a thumbnail and uploads straight to object storage with a **presigned URL** (the API never proxies bytes). No GPS → the user drops a pin or picks an itinerary stop.
- **Placement:** the photo snaps to the nearest itinerary `PlaceRef` within 150 m, else to a Places nearby search, else it stays a raw pin. Photos group into place clusters, and a day filter shows "Day 3 photos".
- **Also from chat:** photos sent to the bot in Telegram / Discord / iMessage during the trip go into the same scrapbook.
- **Privacy:** scrapbooks are private to trip members by default. Originals keep EXIF for members; public share links serve EXIF-stripped renditions. Uploaders can delete their own photos. Max 25 MB per image; images are type-checked server-side.
- **Recap:** "Trip story" view flies the 3D camera from place to place in visit order with that place's photos. It reuses the day-map route data.

### 6.10 PDF export
- **One renderer for every surface:** a `pdf` job in the worker opens the web app's print route (`/print/itinerary/{id}?token=…`) in headless Chromium (Playwright) and prints to PDF. The PDF uses the same React components as the canvas, so it always matches what people see.
- **Contents:** cover (title, dates, travellers, hero photo) → trip overview map + city route → flights & hotels with booking links → one section per day (timeline with times, descriptions, tips, costs; static day-route map; step-by-step legs) → cost breakdown → emergency info / addresses. Optional appendix: scrapbook highlights.
- **Triggers:** canvas "Export PDF", room menu, share page, `/export` in any chat channel (the adapter sends it back as a document).
- **Delivery:** stored in object storage and returned as a 24 h signed URL. The cache key is `(itinerary_id, rev)`, so re-exporting an unchanged revision is instant.
- Maps in the PDF use the Google Static Maps API (encoded polylines), because WebGL maps don't print.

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
| `rooms` | id, code UNIQUE, trip_id, owner_id, locked, expires_at |
| `room_messages` | id, room_id, user_id (null = agent), body, blocks jsonb, created_at |
| `canvas_docs` | itinerary_id PK, rev, doc jsonb (latest snapshot) |
| `canvas_ops` | id, itinerary_id, rev, author_id, author_kind (`user`/`agent`), op jsonb, created_at, UNIQUE(itinerary_id, rev) |
| `photos` | id, trip_id, uploader_id, storage_key, thumb_key, lat, lng, taken_at, place_id, caption, width, height |
| `exports` | id, itinerary_id, rev, storage_key, created_at |
| `itinerary_versions` | variant_id, version, itinerary jsonb, op jsonb, author (user or agent), created_at; PK(variant_id, version) |
| `rooms` | id, code UNIQUE, trip_id, owner_id, locked, expires_at |
| `room_messages` | id, room_id, user_id (null = agent), body, blocks jsonb, created_at |
| `trip_docs` | trip_id, yjs_state bytea, updated_at |
| `photos` | id, trip_id, user_id, storage_key, thumb_key, taken_at, lat, lng, place_id, slot_id, caption, placed_by (`exif`/`match`/`manual`) |
| `exports` | id, kind (`itinerary`/`doc`/`scrapbook`), source_id, version, storage_key, created_at |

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
| POST | `/rooms` | Create room → `{code}` |
| POST | `/rooms/{code}/join` | Join with display name |
| WS | `/ws/rooms/{code}` | Chat, presence, typing, canvas ops, agent progress |
| GET | `/itineraries/{id}/canvas` | Latest snapshot + rev |
| POST | `/itineraries/{id}/ops` | Apply canvas op (also via WS) |
| POST | `/itineraries/{id}/undo` · `/redo` | Per-user undo/redo |
| GET | `/itineraries/{id}/days/{n}/route` | Day map data: stops + legs + polylines |
| POST | `/itineraries/{id}/export` | Start PDF job → signed URL when ready |
| POST | `/trips/{id}/photos/upload-url` | Presigned upload URL |
| POST | `/trips/{id}/photos` | Register uploaded photo (lat/lng/time) |
| GET | `/trips/{id}/photos?bbox=…` | Photos / clusters for the scrapbook map |
| POST | `/webhooks/telegram` · `/webhooks/imessage` | Channel ingress |
| PATCH | `/variants/{id}` | Apply a canvas patch op (`base_version` + op) → new version + warnings |
| GET | `/variants/{id}/versions` | Version history; `POST …/versions/{v}/restore` |
| GET | `/variants/{id}/days/{n}/route` | Day map data: ordered stops + legs with polylines |
| POST | `/rooms` | Create room → code + invite link |
| POST | `/rooms/join` | Join with code + display name → guest session |
| WS | `/rooms/{id}/ws` | Chat, presence, canvas ops, Yjs doc sync |
| POST | `/trips/{id}/photos/upload-url` | Presigned upload URL (object storage) |
| POST | `/trips/{id}/photos` | Register uploaded photo → EXIF + place matching job |
| PATCH | `/photos/{id}` | Manual pin / caption |
| GET | `/trips/{id}/scrapbook` | Places with photo clusters for the 3D map |
| POST | `/exports` | `{kind, source_id}` → PDF job; returns signed download URL when done |

The Discord ingress is the `discord-gateway` service, which posts `ChatEvent`s onto the same queue.

## 9. Non-functional requirements

| Area | Requirement |
|---|---|
| **Latency** | Webhook ack < 1 s. First progress event < 3 s. p50 full 3-variant plan < 60 s (Groq at ~500–1000 tok/s makes this realistic). |
| **Reliability** | Provider calls: timeout + 3 retries with backoff (tenacity), circuit-break per provider. When a provider fails, the agent uses a flagged estimate instead of failing the run. Runs resume from checkpoint after a worker crash. |
| **Idempotency** | `processed_events(channel, event_id)` dedupes platform retries. |
| **Cost** | Per-run token budget (hard stop). Small model for tool-heavy agents. Redis cache: flights 15 min, hotels 1 h, places 7 d. Target < $0.03 LLM cost per 3-variant run. |
| **Security** | Webhook signature/secret checks on every channel. Web auth via Telegram Login / Discord OAuth / email magic link. Signed share tokens. Per-user and per-chat rate limits. Secrets in Secret Manager. Prompt Guard on inbound text. User text is passed as data, never concatenated into system prompts. Tools are read-only. |
| **Privacy** | Bots only see mentions and commands. Preferences are stored per trip; `/forget` deletes a member's data. Photos are private to trip members; EXIF (incl. GPS) is stripped from every served image, with location kept only at place level. |
| **Realtime** | Room message and canvas op fan-out < 500 ms p95. Clients auto-reconnect and replay missed ops from `itinerary_versions` (Cloud Run closes sockets after 60 min). |
| **Canvas edits** | Patch op → validated response < 1 s p95 (deterministic validator only; the LLM is never on the edit path). |
| **Uploads** | Photos go straight to object storage via presigned URL (max 25 MB, images only, MIME and magic-byte checked). Thumbnails (WebP) are generated in the worker. |
| **PDF** | Itinerary export < 10 s; cached per version. |
| **Maps cost** | 3D map and Routes calls are billed per use: day routes are cached per itinerary version, and 3D maps load only when the Scrapbook or 3D toggle is opened. |
| **Observability** | Langfuse traces (agent → tool spans), structured JSON logs with run_id, `plan_runs` cost/latency, a dashboard of p50/p95 and validator failure rate. |
| **Realtime** | Canvas op round-trip p95 < 300 ms. WebSocket reconnect replays missed ops from `rev`. Room fan-out via Redis pub/sub (stateless API instances). |
| **Storage** | Photos and PDFs in S3-compatible object storage (Cloudflare R2: no egress fees) via presigned URLs. Thumbnails are generated client-side and verified server-side. |
| **Accessibility** | Canvas is fully keyboard-editable (reorder with keyboard, not just drag). Map content is mirrored in the timeline list. WCAG AA contrast. |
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
| Web | Next.js (App Router), TypeScript, Tailwind, shadcn/ui, Vercel AI SDK | Streaming generative-UI chat |
| Canvas | dnd-kit (drag), Tiptap + Yjs (trip doc) | Inline editing, collaborative text |
| Maps | Google Maps JS: 2D vector map for day routes, `maps3d` (`Map3DElement`, `Marker3DInteractiveElement`, `PopoverElement`, `Polyline3DElement`) for the scrapbook | Photorealistic 3D landmarks + clickable 3D markers |
| Realtime | FastAPI WebSockets + Redis pub/sub | Rooms, presence, live canvas |
| Storage | Cloudflare R2 (S3 API) | Photos, thumbnails, PDFs; no egress fees |
| PDF | Playwright (headless Chromium) in the worker | Same template as the web view |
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
apps/web/                 Next.js: chat, canvas/, maps/ (day route + 3D scrapbook), rooms/, print/ (PDF views)
services/api/             FastAPI: routers/, ws/ (rooms), adapters/{telegram,discord,imessage}.py, db/, auth/, storage.py
services/agents/          LangGraph: graph.py, nodes/, tools/, schemas.py, validator.py, legs.py (mode optimiser), patch.py (canvas ops), llm.py
services/worker/          arq jobs: plan runs, PDF export (Playwright), photo EXIF + place matching, thumbnails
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
| **M2 API + web chat + canvas** | FastAPI, Postgres, arq worker, SSE, Next.js chat, canvas (timeline, inline edits, patch ops, versions), day route map + mode optimiser, PDF export, share links | A full solo flow in the browser: plan → edit on canvas → see each day's route → export PDF |
| **M3 Groups: rooms + channels** | Aggregator, 3-variant fan-out, refine routing, web rooms (codes, WebSockets, live canvas, Yjs trip doc), Telegram → Discord → iMessage adapters, polls/votes, `export` command | The §5.3 conversation works in a web room and on all three chat apps |
| **M4 Scrapbook** | R2 uploads, EXIF + place matching, photos from chat bots, 3D map with interactive markers + popover galleries, fly-through replay, scrapbook PDF | Upload 20 trip photos → they appear on the 3D map at the right landmarks |
| **M5 Hardening + deploy** | Langfuse, rate limits, caching, CI evals, Cloud Run + Vercel, demo video | Public demo URL; CI green |

## 14. Risks

| Risk | Mitigation |
|---|---|
| Provider APIs change or close (as Amadeus did) | Each provider sits behind a tool interface, with recorded fixtures and estimate fallbacks |
| iMessage depends on a self-hosted Mac + BlueBubbles | Isolated adapter, documented setup, feature-flagged; a managed relay (e.g. Sendblue) can replace it behind the same adapter |
| Open-weight models are weaker at long structured output | Small typed steps, JSON-schema output, deterministic validator + repair loop |
| Groq model deprecations | Model IDs live in env; a nightly eval catches regressions |
| Group spam / abuse | Mentions-only, rate limits, organiser-only `plan` option |
| Photorealistic 3D coverage is uneven (some landmarks/regions are not covered) | Per-region coverage check → 2D fallback with the same markers; the feature never breaks, it only gets flatter |
| Google Maps cost (3D tiles, Routes, Places) | Route/Places caching, field masks, map loads only on map views, per-key quotas and budget alerts |
| Room codes are guessable | 31⁴ ≈ 920k codes per prefix, plus join rate limiting, owner lock, code rotation and expiry |
| Inappropriate photo uploads | Private-by-default scrapbooks, member reporting, owner delete; image moderation before any public share |
| Photorealistic 3D coverage is patchy outside major cities | Fall back to satellite + terrain; the scrapbook works fully in 2D |
| Concurrent canvas edits conflict | Per-slot optimistic concurrency + version history; the trip doc uses a CRDT |
| Room codes guessed or shared publicly | 32⁶ code space, join rate limits, owner can rotate the code or lock the room |
| Google Maps bills grow with usage | Cache routes per version, lazy-load 3D, set per-key quotas and billing alerts |

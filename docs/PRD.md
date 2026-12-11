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
9. **Scrapbook:** after (or during) the trip, people pin photos on a 3D map built from OpenStreetMap (buildings, terrain and landmark models). Tap a landmark to see everyone's photos from it.
10. **PDF export:** any itinerary, from any surface, exports to a polished PDF.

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
| `itinerary` | Opens / updates the **canvas** (§5.4) | Formatted day summary + "Open on web" link + PDF |
| `day_map` | Interactive day map with routed legs (§5.5) | Map image of the day's route (rendered by MapLibre in the worker) |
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

The canvas is a **structured editor bound to the `Itinerary` JSON**, not free text, so every edit stays valid data that the map, validator and PDF can use.

**Direct editing (no forms):**
- Click a time or title to edit it inline. Drag a slot to reorder it or move it to another day.
- `+` between slots opens place search inline (Photon autocomplete over OSM + Overture places) to add a stop.
- Delete with a hover action. Undo / redo with ⌘Z / ⇧⌘Z.
- Everything also works from the keyboard (reorder without dragging), and map content is mirrored in the timeline list for screen readers.
- **Lock** a slot (🔒) so the agent never moves it during a refine.
- Highlight any slot and "Ask Wayfare" for an agent change scoped to it ("find a cheaper lunch near here").
- The **Trip doc** tab is a rich-text document (Tiptap) the group writes together: notes, packing list, who pays for what, plus an embedded live itinerary block.

**One edit pipeline:** human edits and agent edits are the same thing, a JSON **patch op** (`move_slot`, `update_slot`, `add_slot`, `remove_slot`, `lock_slot`) against a versioned itinerary.
1. The client applies the op optimistically.
2. The server checks `base_version`, applies it, recomputes affected travel legs (Valhalla / Transitous) and runs the **deterministic validator only** (no LLM, < 1 s).
3. Warnings render inline on the slot ("⚠ arrives 18:20, closes 18:00"), each with a **Fix with Wayfare** button that hands the problem to the agent.
4. Each accepted op creates an `itinerary_versions` row, which gives history, undo and "restore this version".

### 5.5 Day-by-day route map
Pick a day chip (`Day 1 · Lisbon`, `Day 2 · Sintra`…) and the map shows:
- Numbered markers in visit order, with the hotel as start/end, and a photo + time on hover.
- **One polyline per leg, styled by mode:** walking = dotted, metro/bus/tram = solid in the line's colour, taxi/ride-hail = dashed, train = thick.
- A **leg card** for each hop: mode, duration, distance, cost, and for transit the line name, boarding stop, departure time and number of stops.
- The timeline and map are linked: hovering a slot highlights its marker and legs; clicking a marker scrolls the timeline.
- A day summary: total walking km, total transit cost, total time moving.
- A 2D / 3D toggle (3D uses the same MapLibre 3D map as the scrapbook: extruded OSM buildings, terrain, landmark models).

**Leg mode optimiser (deterministic, in the Scheduler):** for each consecutive pair of stops it fetches candidate routes for `WALK`, `TRANSIT` and `DRIVE` (taxi estimate) from **Valhalla** (walk, drive) and **Transitous** (public transit, MOTIS over open GTFS feeds), then picks the lowest score:

```
score = duration_min × value_of_time(comfort) + cost × 1.0 + penalties
```
- `value_of_time`: budget = low (prefers walking and transit), mid = medium, luxury = high (taxi is fine).
- Penalties: walking beyond the pace limit (relaxed 15 min, balanced 25 min, packed 35 min), walking after dark or in rain (Open-Meteo), too many transfers, or exceeding the day's remaining transport budget.
- Transit fares come from GTFS fare data where the feed publishes it, otherwise a per-city fare table; taxi cost from a per-city fare table; both are labelled *estimate* when not from a live source.
- Hard rules: always walk under 800 m; never exceed the day's remaining budget; mobility constraints cap walking at 10 min.
- The reason for the winning choice is stored on the leg and shown ("metro: 9 min, €1.80; a taxi saves 4 min for €11").
- Route candidates are cached per (origin, destination, mode, hour bucket) for 24 h.

The result is stored on each `Leg`, so the map, PDF and chat all show the same route.

### 5.6 Web rooms (join by code)
A web-native group chat for people who don't share a chat app.
- **Create room** → a 6-character code (`K7P-2QX`, no ambiguous characters) + invite link + QR code.
- **Join** with code + display name; no account needed (guest session, upgradeable later). Max 12 members.
- The room has realtime chat with presence and typing indicators. Members talk to each other and mention `@wayfare` to involve the agent, exactly like in Telegram. Room messages enter the same `ChatEvent` path as the chat apps (`channel = "web_room"`), so the Group Aggregator treats a room exactly like a group chat.
- Limits: 1 message/s per member.
- The room's canvas is **shared and live**: everyone sees edits, cursors and agent progress in real time.
- The owner can rotate the code, remove members or lock the room. Codes expire after 30 days of inactivity.
- Join attempts are rate-limited per IP (code-guessing protection: 32⁶ ≈ 1 billion codes, plus a 10-attempts/min limit).

**Realtime transport:** FastAPI WebSockets, fanned out across instances with Redis pub/sub. Concurrent canvas edits use per-slot optimistic concurrency: ops on different slots merge; a stale op on the same slot is rejected and the client rebases. The Trip doc uses Yjs (CRDT) over the same socket, because free-form text needs character-level merging.

### 5.7 3D travel scrapbook
- **Add photos** from the web (drag-and-drop, multi-upload) or by **sending photos to the bot** in Telegram / Discord / iMessage. They attach to the active trip.
- The worker reads EXIF GPS + timestamp, then matches each photo to the nearest itinerary stop (within 150 m and the slot's time window), falling back to the nearest named POI in the places index (Overture + OSM). Photos without GPS go to an "unplaced" tray where users drop them on the map.
- **The map** is a 3D OpenStreetMap scene in **MapLibre GL JS** (globe projection, pitch and bearing), built in layers (details in §6.6):
  1. OSM vector tiles with **every building extruded to its real height** (`fill-extrusion` on `render_height`).
  2. **3D terrain** from an open elevation model (Mapterhorn DEM), so hills and valleys are real.
  3. **Landmark models**: famous places like the Taj Mahal, Colosseum or Eiffel Tower are swapped for detailed glTF models rendered through Three.js (`maplibre-gl-three`), with the plain extrusion hidden underneath.
  - Every place with photos gets a clickable marker (a photo thumbnail + count, as an HTML marker anchored at the landmark's height).
  - Tapping it opens a popup gallery: all photos from that place, who added them, when, and captions. Swipe through, or open full-screen.
  - **Fly-through**: "Replay trip" animates the camera (`flyTo` with pitch/bearing) stop to stop, day by day, along the travelled route drawn as a line layer.
  - On low-end devices (no WebGL2 or a slow GPU) it falls back to the flat 2D map with the same markers.
- Uploaders can delete their own photos; trip owners can remove any photo.
- Two levels: a **trip scrapbook** (shared with trip members) and **My travel map** (every place a user has been, across all trips).
- Scrapbooks export to PDF as well (a photo-book layout with a map per day).

### 5.8 PDF export
- Available for itineraries, trip docs and scrapbooks, from the canvas (`Export → PDF`), from rooms, and from chat channels (`export` → the bot replies with the PDF file).
- **One template:** the PDF is the same React page as the web share view with a print stylesheet, rendered by headless Chromium (Playwright `page.pdf()`) in the worker. Web and PDF can't drift apart.
- Contents: cover (trip, dates, travellers, total cost), one page per day (timeline, a static map of the day's route, leg details, booking links as clickable URLs and QR codes), cost breakdown, hotel and transport summary, and the trip doc notes.
- Maps in the PDF are rendered by MapLibre in the same headless Chromium (WebGL via SwiftShader), captured as images and embedded, so no static-map API is needed. OSM attribution is printed on every map.
- PDFs are cached in object storage per `itinerary_version` and delivered as a 24 h signed URL, so a repeat export is instant.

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
| **Route Planner** | City order, nights per city, day allocation, inter-city legs. | Valhalla matrix, Transitous | `openai/gpt-oss-120b` |
| **Transport Agent** | Flights + trains/buses; picks options by price/duration/time-of-day; builds deep links. | Duffel offer requests, Transitous (rail/bus) | `openai/gpt-oss-20b` |
| **Lodging Agent** | Hotels per city by tier, rating, and proximity to that city's activity clusters. | LiteAPI rates, places index | `openai/gpt-oss-20b` |
| **Day Planner** | *What* each day holds: attractions, restaurants (dietary-aware), must-visits pinned, geo-clustered, weather-aware (indoor on rain days). | Places index (Overture + OSM), Wikidata, Open-Meteo | `openai/gpt-oss-120b` |
| **Scheduler** | *When*: hour-by-hour timeline. The LLM orders stops; code computes times from the Valhalla matrix, opening hours, typical visit durations and meal windows. | Valhalla matrix, Transitous | `openai/gpt-oss-20b` + solver |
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
    place_id: str                       # Overture GERS id, or OSM "way/123"
    osm_id: str | None                  # used to find a 3D landmark model
    wikidata: str | None                # "Q9141" (Taj Mahal): photo, description, popularity
    name: str; address: str
    lat: float; lng: float
    popularity: float | None            # Wikipedia pageviews + Wikidata sitelinks, normalised 0–1
    price_level: int | None
    opening_hours: list[str]            # parsed from the OSM opening_hours tag, for the slot's weekday
    website: str | None; osm_url: str
    photo_url: str | None               # Wikimedia Commons image (Wikidata P18)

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
    warnings: list[str] = []            # set by the validator, shown inline on the canvas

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
2. No overlapping slots; every gap between places ≥ the routed ETA plus a buffer.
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

### 6.6 Open map and geodata stack (OpenStreetMap)
Wayfare uses **no Google Maps services**. Everything on the map comes from open data. There's a second reason this has to be all-or-nothing: Google's terms require Places and Routes results to be shown on a Google map, so the base map, places and routing switch together.

| Need | Open component | Notes |
|---|---|---|
| Map rendering (2D + 3D) | **MapLibre GL JS** | Globe projection, pitch/bearing, `fill-extrusion`, terrain, custom 3D layers |
| Base tiles | **OpenFreeMap** vector tiles (OSM, OpenMapTiles schema) | Free, no API key. In production, self-host the same tiles as PMTiles on R2 (Planetiler build) |
| 3D buildings | OSM `building` layer → `fill-extrusion` on `render_height` / `render_min_height` | Every mapped building at its real height |
| Terrain | **Mapterhorn** `raster-dem` | Real elevation + hillshade |
| Landmark models | Three.js via **`maplibre-gl-three`** (glTF + 3D Tiles) | See the pipeline below |
| Places / POIs | **Overture Maps Places** + OSM tags (Overpass) in **Postgres + PostGIS** | Imported per destination; OSM adds `opening_hours`, `cuisine`, `diet:vegetarian`, `wheelchair` |
| Search / geocoding | **Photon** (OSM) | Autocomplete on the canvas; self-hostable |
| Walk / drive / taxi routing + matrices | **Valhalla** | Self-hosted container; the public FOSSGIS instance works for development |
| Public transit routing | **Transitous** (MOTIS over open GTFS feeds) | Lines, departures, transfers; self-host MOTIS for production |
| Place photos, descriptions, popularity | **Wikidata + Wikimedia Commons**, Wikipedia pageviews | Replaces Google photos and ratings |
| PDF maps | MapLibre rendered in the worker's headless Chromium | No static-map API needed |

**3D landmark pipeline:** this is how the Taj Mahal shows up as a real 3D model, not a grey box. Each landmark place (`tourism=attraction`, `historic=*`, or high popularity) is resolved to its OSM id and Wikidata id, then the best available model is picked:
1. **Curated model:** for the ~200 most-visited landmarks (ranked by Wikipedia pageviews), an openly licensed glTF (CC0 / CC-BY, from the OSM 3D Model Repository, Wikimedia Commons or Sketchfab's CC library), stored in R2 with its attribution.
2. **3DMR model:** an OSM feature tagged `3dmr=<id>` links to a model in the OSM 3D Model Repository, which is fetched and cached.
3. **Generated model:** the worker runs **OSM2World** on the landmark's OSM building parts and exports glTF. Domes, minarets and roof shapes (`roof:shape=dome|onion`, `building:part`, heights) are rendered, so well-mapped monuments like the Taj Mahal come out recognisable. The result is cached in R2.
4. **Fallback:** the plain height extrusion.

Models are placed at the landmark's coordinates and ground height (`getEcefMatrix`), scaled and rotated to fit the OSM footprint, and the extruded building underneath is hidden with a layer filter on its OSM id. Models load only within ~2 km of the camera, so the scene stays light.

**Licensing:** OSM data is ODbL, so "© OpenStreetMap contributors" appears on every map, PDF and share page. Model credits appear in the landmark's popup.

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
| `itinerary_versions` | variant_id, version, itinerary jsonb, op jsonb, author (user or agent), created_at; PK(variant_id, version) |
| `rooms` | id, code UNIQUE, trip_id, owner_id, locked, expires_at |
| `room_messages` | id, room_id, user_id (null = agent), body, blocks jsonb, created_at |
| `trip_docs` | trip_id, yjs_state bytea, updated_at |
| `photos` | id, trip_id, user_id, storage_key, thumb_key, taken_at, lat, lng, place_id, slot_id, caption, placed_by (`exif`/`match`/`manual`) |
| `exports` | id, kind (`itinerary`/`doc`/`scrapbook`), source_id, version, storage_key, created_at |
| `places` | id (GERS or OSM id), osm_id, wikidata, name, category, geom (PostGIS point), tags jsonb, popularity, photo_url, refreshed_at |
| `landmark_models` | osm_id PK, wikidata, source (`curated`/`3dmr`/`osm2world`), storage_key, scale, rotation, height_offset, attribution |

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
| **Maps** | No per-load map fees (open stack). Day routes are cached per itinerary version; landmark models load lazily within ~2 km of the camera; the 3D scene stays ≥ 30 fps on a 2022 mid-range laptop, otherwise it drops to 2D. Respect fair-use limits on public OSM services (Nominatim/Photon/Valhalla), and self-host before launch. |
| **Observability** | Langfuse traces (agent → tool spans), structured JSON logs with run_id, `plan_runs` cost/latency, a dashboard of p50/p95 and validator failure rate. |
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
| Maps | MapLibre GL JS + OpenFreeMap vector tiles (OSM), Mapterhorn terrain, `maplibre-gl-three` + Three.js for glTF landmarks | Fully open, no per-load fees, 3D buildings + terrain + landmark models |
| Realtime | FastAPI WebSockets + Redis pub/sub | Rooms, presence, live canvas |
| Storage | Cloudflare R2 (S3 API) | Photos, thumbnails, PDFs; no egress fees |
| PDF | Playwright (headless Chromium) in the worker | Same template as the web view |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic | Async, typed, native SSE |
| Agents | LangGraph + `langchain-groq` | Explicit graph, `Send` fan-out, checkpoints, interrupts |
| LLMs | Groq: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, Llama Prompt Guard 2 | Open-weight, very fast, cheap; self-hostable |
| Queue / cache | Redis (Upstash) + arq | Async jobs, pub/sub for progress |
| DB | Postgres (Supabase) + PostGIS | Relational + JSONB + checkpoints + nearest-place queries |
| Providers | Duffel (flights), LiteAPI (hotels), Open-Meteo, Frankfurter | Amadeus Self-Service was shut down on 17 Jul 2026 |
| Geodata | Overture Maps Places + OSM (Overpass), Photon geocoding, Valhalla (walk/drive), Transitous (transit), Wikidata + Wikimedia Commons | Open data end to end (§6.6) |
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
| **M1 Core planner** | Schemas, LLM client (Groq), tools (places index, Valhalla, Transitous, Duffel, LiteAPI, weather, FX), single-variant graph, validator, eval harness, CLI | `python -m agents.cli "4 days Tokyo, mid, food"` prints a valid itinerary; evals pass |
| **M2 API + web chat + canvas** | FastAPI, Postgres, arq worker, SSE, Next.js chat, canvas (timeline, inline edits, patch ops, versions), day route map + mode optimiser, PDF export, share links | A full solo flow in the browser: plan → edit on canvas → see each day's route → export PDF |
| **M3 Groups: rooms + channels** | Aggregator, 3-variant fan-out, refine routing, web rooms (codes, WebSockets, live canvas, Yjs trip doc), Telegram → Discord → iMessage adapters, polls/votes, `export` command | The §5.3 conversation works in a web room and on all three chat apps |
| **M4 Scrapbook** | R2 uploads, EXIF + place matching, photos from chat bots, 3D map with interactive markers + popover galleries, fly-through replay, scrapbook PDF | Upload 20 trip photos → they appear on the 3D map at the right landmarks |
| **M5 Hardening + deploy** | Langfuse, rate limits, caching, CI evals, Cloud Run + Vercel, demo video | Public demo URL; CI green |

## 13a. Implementation notes (as built)

- **M2 progress streaming** uses plain SSE from FastAPI with typed events (`progress`, `message`, `itinerary`, `done`,
  `error`) replayed from a Redis list, instead of the Vercel AI SDK protocol. LLM output is structured (not token
  streams), so the AI SDK added nothing, and replay-from-offset makes reconnects and multi-instance APIs trivial.
- **Durable agent state** is the itinerary itself: every version stores its `PlanContext` (windows, cities, candidates,
  offsets), so refinements re-enter the graph at the day planner and canvas edits re-time days without re-running
  research. A LangGraph checkpointer is not needed for that; add one if runs ever need mid-graph resume.
- **One itinerary per trip** with an append-only version history (agent replans, refinements, canvas edits and
  restores are all versions). Variant comparison lands with group planning in M3.
- **Auth before accounts:** a per-trip edit key (hashed at rest, sent as `X-Trip-Key`, handed between browsers via the
  URL fragment) and HMAC-signed read-only share links. Real accounts arrive with rooms in M3.

- **M4 photo uploads go through the API** (multipart, 25 MB cap) instead of presigned browser PUTs: free
  S3-compatible stores differ in CORS support, and proxying works on all of them. Photos are served via short-lived
  signed URLs; landmark models are served by the API from its own copy.
- **Landmark models come from the OSM 3D Model Repository** (tiers 2 and 4 of §6.6). Curated models and OSM2World
  generation are not built yet; places without a 3DMR model show OpenStreetMap's extruded buildings. Lookups also run
  for photos taken off the planned route (keyed by ~100 m cell).
- **"My travel map" across trips** needs user accounts and is deferred with them.
- **Everything runs on free services** (see the README table); paid providers stay optional with free fallbacks.
- **M5 deploy is free-tier:** Supabase (Postgres + Storage), Northflank Sandbox (API and worker as separate always-on
  services + Redis add-on), Vercel. Render's free web service is the no-card fallback (no free workers: `ROLE=all` runs
  API, worker and Discord relay in one 512 MB container). Not Cloud Run (needs billing) or Upstash (arq's polling
  exceeds its command quota).
  Day maps are left out of server-rendered PDFs on that tier (`PDF_MAPS=0`): WebGL in Chromium needs ~280 MB more.
- **Rate limits** are per client IP in Redis on every costly route; LLM quota exhaustion is reported to the chat.
- **Langfuse** traces each agent graph run and each Concierge turn (session = trip) when its keys are set.
- **M6 ready-made trips feed:** curated templates live in git (`api/feed/data/*.json`) and are synced into a
  `templates` table on API startup (content-hashed, advisory-locked), so every deploy carries the feed. Using one
  copies the itinerary, planning context included, into a new trip, shifted to the chosen dates (default: three
  weeks out on the same weekday, so opening hours still hold; other weekdays are re-validated). It then behaves like
  any plan: canvas edits, refinements by chat, rooms. Templates come from the real planner (`python -m api.feed
  generate`); publishing user trips to the feed (moderation) is not built.
- **Backend completion:** room lock, member removal and 30-day code expiry (PRD 5.6) are built; QR codes are a web
  concern. PDFs live in object storage keyed by itinerary version or photo fingerprint (PRD 5.8), streamed through
  the API rather than as 24 h signed links (no bucket CORS needed). Presence uses heartbeats with a 75 s expiry.
  `POST /me/trips` gives account-less dashboards from the keys a browser holds. Concierge calls are traced too.
- **Evals** run weekly and on demand against the live LLM (they spend real quota), not on every push. The demo video
  waits for the public deploy.

## 14. Risks

| Risk | Mitigation |
|---|---|
| Provider APIs change or close (as Amadeus did) | Each provider sits behind a tool interface, with recorded fixtures and estimate fallbacks |
| iMessage depends on a self-hosted Mac + BlueBubbles | Isolated adapter, documented setup, feature-flagged; a managed relay (e.g. Sendblue) can replace it behind the same adapter |
| Open-weight models are weaker at long structured output | Small typed steps, JSON-schema output, deterministic validator + repair loop |
| Groq model deprecations | Model IDs live in env; a nightly eval catches regressions |
| Group spam / abuse | Mentions-only, rate limits, organiser-only `plan` option |
| Not every landmark has a detailed 3D model | Three-tier fallback (curated model → OSM2World model from OSM building parts → plain extrusion); the feature never breaks, it only gets simpler |
| Free public geodata services (OpenFreeMap, Transitous, public Valhalla/Photon) have fair-use limits and no SLA | Cache aggressively; everything is self-hostable (PMTiles on R2, Valhalla and Photon containers, MOTIS) and switched by env var when traffic grows |
| OSM POIs lack ratings and reviews | Popularity from Wikipedia pageviews + Wikidata sitelinks; the LLM uses tags (cuisine, heritage, tourism=attraction) for quality signals |
| Inappropriate photo uploads | Private-by-default scrapbooks, member reporting, owner delete; image moderation before any public share |
| Concurrent canvas edits conflict | Per-slot optimistic concurrency + version history; the trip doc uses a CRDT |
| Room codes guessed or shared publicly | 32⁶ code space, join rate limits, owner can rotate the code or lock the room |

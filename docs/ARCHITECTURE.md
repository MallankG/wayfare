# Wayfare — System Architecture

Diagrams are Mermaid, so GitHub renders them inline.

## 1. System overview

```mermaid
flowchart LR
    subgraph Channels["Chat channels"]
        TG["Telegram group / DM"]
        DC["Discord server / DM"]
        IM["iMessage group / DM"]
        WEB["Next.js web app<br/>chat · canvas · rooms<br/>day maps · 3D scrapbook"]
    end

    subgraph Edge["Ingress"]
        TGW["/webhooks/telegram<br/>(secret-token header)"]
        DGW["discord-gateway<br/>(discord.py, mentions only)"]
        BB["BlueBubbles server<br/>(self-hosted Mac)"]
        IMW["/webhooks/imessage<br/>(shared-secret)"]
    end

    subgraph API["FastAPI · api service"]
        ADP["Channel adapters<br/>→ ChatEvent"]
        REST["REST + SSE<br/>/trips /runs /variants<br/>/exports /photos"]
        WS["WebSockets<br/>rooms · presence ·<br/>canvas ops · Yjs doc"]
        PATCH["Patch-op engine<br/>+ deterministic validator"]
        AUTH["Auth: Telegram Login,<br/>Discord OAuth, magic link"]
    end

    subgraph Async["Async layer"]
        Q[("Redis<br/>arq queue · pub/sub · cache")]
        W["worker service<br/>LangGraph runtime ·<br/>PDF (Playwright) ·<br/>EXIF + place matching"]
    end

    subgraph LLM["LLM layer (open-weight models)"]
        GROQ["Groq API<br/>gpt-oss-120b · gpt-oss-20b"]
        PG2["Llama Prompt Guard 2<br/>(injection screen)"]
        SELF["Optional: vLLM / Ollama<br/>(same OpenAI-compatible API)"]
    end

    subgraph Data["Data"]
        PG[("Postgres<br/>trips · prefs · variants · versions<br/>rooms · messages · photos<br/>LangGraph checkpoints")]
        R2[("Cloudflare R2<br/>photos · thumbnails · PDFs")]
    end

    subgraph Providers["Travel data (read-only tools)"]
        DUF["Duffel<br/>flights"]
        LITE["LiteAPI<br/>hotels"]
        GEO["Open geodata<br/>Overture + OSM places (PostGIS)<br/>Photon · Wikidata"]
        VAL2["Valhalla<br/>walk · drive · matrices"]
        TRS["Transitous (MOTIS)<br/>public transit"]
        TILES["OpenFreeMap tiles · Mapterhorn DEM<br/>landmark glTF (R2)"]
        WX["Open-Meteo<br/>weather"]
        FX["Frankfurter<br/>FX rates"]
    end

    TG --> TGW --> ADP
    DC --> DGW --> ADP
    IM --> BB --> IMW --> ADP
    WEB <--> REST
    WEB <--> WS
    WS --> PATCH --> PG
    WS <-->|fan-out| Q
    WEB -- "presigned upload" --> R2
    WEB -- "MapLibre 2D/3D" --> TILES
    W <--> R2
    ADP --> Q
    REST --> Q
    Q <--> W
    W --> GROQ
    W --> PG2
    W -.-> SELF
    W <--> PG
    REST <--> PG
    W --> DUF & LITE & GEO & VAL2 & TRS & WX & FX
    W -- "progress events" --> Q -- "SSE / message edits" --> REST
    ADP -- "outbound replies, cards, polls" --> TG & DC & BB
```

**Why this shape**
- Webhooks only **ack and enqueue** (< 1 s). Planning runs take 30–90 s, so they live in the worker. Chat platforms retry slow webhooks, which would otherwise double-run plans.
- All channels normalise to one `ChatEvent` and render one `OutboundMessage`. The agent graph has no idea which platform it is talking to.
- One LLM client (OpenAI-compatible) points at Groq by default. Swapping `LLM_BASE_URL` to a vLLM or Ollama server runs the same open-weight models self-hosted.
- Every tool is **read-only** (search + price + deep-link, no booking), so a prompt injection can't spend money.
- **Canvas edits never touch the LLM.** Human and agent changes are the same patch op, applied by the API with a version check and validated by deterministic code in < 1 s. The agent is called only when someone clicks "Fix with Wayfare" or asks in chat.
- **Photos never pass through the API.** The browser uploads straight to R2 with a presigned URL; the worker reads EXIF, strips it from served copies, makes thumbnails and matches each photo to a place.
- **Maps are fully open.** MapLibre + OpenStreetMap tiles, Valhalla, Transitous and Overture places: no per-load fees, and Google's display terms don't apply. Every public service used in development can be self-hosted.
- **PDFs use the web template.** The worker renders the print view with headless Chromium, so the PDF can't drift from what users see.

## 2. Agent graph (LangGraph)

```mermaid
flowchart TD
    START((start)) --> GUARD["Prompt Guard screen"]
    GUARD --> CON["Concierge<br/>slot-filling · suggestions"]
    CON -->|missing info| ASK["ask user<br/>(interrupt)"] --> CON
    CON -->|solo| BRIEF["1 TripBrief"]
    CON -->|group| AGG["Group Aggregator<br/>hard constraints + weighted prefs<br/>→ 2–3 variant briefs"]
    AGG --> FAN{{"Send() fan-out<br/>one branch per variant"}}
    BRIEF --> FAN
    FAN --> ROUTE["Route Planner<br/>city order · nights · legs"]
    ROUTE --> TRN["Transport Agent<br/>Duffel · Transitous"]
    ROUTE --> LDG["Lodging Agent<br/>LiteAPI · places index"]
    TRN --> DAY["Day Planner<br/>what to do each day"]
    LDG --> DAY
    DAY --> SCH["Scheduler<br/>hour-by-hour timeline<br/>(deterministic timing)"]
    SCH --> VAL{"Validator / Critic<br/>budget · hours · overlaps ·<br/>travel time · must-visits"}
    VAL -->|"fail (≤2 loops)"| ROUTE
    VAL -->|"fail (≤2 loops)"| DAY
    VAL -->|"fail (≤2 loops)"| SCH
    VAL -->|pass| JOIN["Join variants"]
    JOIN --> PRES["Present<br/>cards · poll · web link"]
    PRES --> END((end))
    PRES -.->|"refine: 'swap day 3 dinner'"| REF["Refine router<br/>→ earliest affected node"]
    REF -.-> DAY
    REF -.-> LDG
    REF -.-> ROUTE
```

## 3. Group planning sequence

```mermaid
sequenceDiagram
    autonumber
    participant A as Alice
    participant B as Bob
    participant C as Chat platform
    participant API as FastAPI
    participant W as Worker (LangGraph)
    participant DB as Postgres

    A->>C: /newtrip Lisbon + Porto, Mar 10–16
    C->>API: webhook (ChatEvent)
    API->>DB: create trip, members
    API-->>C: "Trip started — tell me your budget & vibe"
    A->>C: @Wayfare €900 max, love food, slow mornings
    B->>C: @Wayfare €1200, nightlife, no hostels
    C->>API: webhooks
    API->>W: enqueue parse_preferences
    W->>DB: preferences(parsed)
    A->>C: @Wayfare plan
    API->>W: enqueue plan_run
    W-->>C: progress edits ("✈️ flights… 🏨 hotels…")
    W->>DB: 3 itinerary_variants
    W-->>C: 3 variant cards + native poll
    A->>C: votes Balanced
    B->>C: votes Balanced
    C->>API: poll answers → votes
    API-->>C: "Balanced wins 🎉 — open full itinerary"
```

## 4. Canvas edit (human or agent, same path)

```mermaid
sequenceDiagram
    autonumber
    participant U as Alice (canvas)
    participant B as Bob (same room)
    participant WS as API WebSocket
    participant P as Patch engine
    participant R as Valhalla / Transitous (cached)
    participant DB as Postgres

    U->>U: drag "Pena Palace" to 09:30 (optimistic)
    U->>WS: op move_slot {slot, to, base_version: 7}
    WS->>P: apply
    P->>DB: version still 7?
    alt stale on the same slot
        P-->>U: reject + latest version → client rebases
    else ok
        P->>R: recompute legs in and out of the slot
        P->>P: deterministic validator (hours, overlaps, budget, pace)
        P->>DB: itinerary_versions v8 (op, author=Alice)
        P-->>WS: v8 + warnings
        WS-->>U: ack v8 ("⚠ Moorish Castle now closes before you arrive")
        WS-->>B: broadcast v8 (Redis pub/sub across instances)
    end
    U->>WS: "Fix with Wayfare"
    WS->>DB: enqueue refine (scope = that day, locked slots kept)
    Note over WS,DB: the worker's agent emits patch ops through the same engine
```

## 5. Scrapbook photo pipeline

```mermaid
flowchart LR
    UP["Web upload<br/>or photo sent to bot"] -->|presigned PUT| R2[("R2 original")]
    UP -->|register| API["POST /trips/{id}/photos"]
    API --> Q[("Redis queue")] --> W["worker"]
    W --> EX["read EXIF<br/>GPS + time"]
    EX -->|has GPS| M["match to itinerary stop<br/>(≤150 m, slot time window)"]
    M -->|no stop| NB["nearest POI<br/>(PostGIS places index)"]
    EX -->|no GPS| TRAY["Unplaced tray<br/>(user pins manually)"]
    M --> SAVE
    NB --> SAVE["photos row<br/>place_id · slot_id"]
    W --> TH["WebP thumbnail,<br/>EXIF stripped"] --> R2T[("R2 thumbs")]
    SAVE --> MAP["MapLibre 3D map: photo marker<br/>per place → popup gallery"]
    R2T --> MAP
```

## 6. 3D map rendering (OpenStreetMap)

```mermaid
flowchart TD
    subgraph Browser["Browser · MapLibre GL JS (globe, pitch, bearing)"]
        BASE["OpenFreeMap vector tiles<br/>(OSM roads, labels, landuse)"]
        EXT["fill-extrusion layer<br/>OSM buildings at render_height"]
        DEM["Mapterhorn raster-dem<br/>3D terrain + hillshade"]
        THREE["maplibre-gl-three layer<br/>Three.js glTF landmarks"]
        UI["HTML markers + popups<br/>photos · route lines · flyTo replay"]
    end
    LM["landmark place<br/>(osm_id, wikidata)"] --> PICK{"best model?"}
    PICK -->|1| CUR["curated CC0/CC-BY glTF<br/>(top ~200 landmarks)"]
    PICK -->|2| TDMR["OSM 3D Model Repository<br/>(3dmr tag)"]
    PICK -->|3| O2W["OSM2World export<br/>from OSM building parts"]
    PICK -->|4| FLAT["plain extrusion"]
    CUR & TDMR & O2W --> R2[("R2 model cache<br/>+ attribution")]
    R2 --> THREE
    THREE -.->|hides the extruded building under it| EXT
    FLAT --> EXT
```

## 7. Deployment (free tier)

```mermaid
flowchart LR
    GH["GitHub main"] -->|Actions: lint · types · tests · image build<br/>weekly evals · keepalive| NF
    subgraph NF["Northflank Sandbox (always on)"]
        API["wayfare-api (ROLE=api)<br/>FastAPI + Discord relay"]
        WK["wayfare-worker (ROLE=worker)<br/>arq: agents, photos, PDFs"]
        RD[("Redis add-on<br/>queue · events · pub/sub · rate limits")]
    end
    subgraph SB["Supabase"]
        PG[("Postgres via session pooler<br/>Alembic on startup · RLS on every table")]
        ST[("Storage, S3 API<br/>photos, landmark models")]
    end
    GH --> VC["Vercel Hobby<br/>Next.js web"]
    API & WK --> RD
    API & WK --> PG
    API & WK --> ST
    WK --> GROQ["Groq free tier"]
    WK -.->|traces| LF["Langfuse Hobby"]
    TG["Telegram / Discord / iMessage"] -->|webhooks| API
```

One image, three roles (`ROLE=all|api|worker`). Northflank's free Sandbox runs the API and the worker as separate
always-on services with a Redis add-on. Render's free tier is the no-card fallback: it has no free background
workers, so `ROLE=all` runs the worker inside the web service, which sleeps when idle.

Supabase details that shape the code:

- The free direct database host is IPv6-only, so the app connects through the IPv4 session pooler.
- Every table gets row-level security with no policies, so Supabase's auto-generated REST API can't read them. The
  app connects as the tables' owner and isn't affected.
- Free projects pause after a week without database activity; a scheduled workflow calls `/health/db`.

Room WebSockets run on the API; clients reconnect and replay missed versions after a restart.

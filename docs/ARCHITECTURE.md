# Wayfare — System Architecture

Diagrams are Mermaid, so GitHub renders them inline.

## 1. System overview

```mermaid
flowchart LR
    subgraph Channels["Chat channels"]
        TG["Telegram group / DM"]
        DC["Discord server / DM"]
        IM["iMessage group / DM"]
        WEB["Next.js web chat<br/>(interactive generative UI)"]
    end

    subgraph Edge["Ingress"]
        TGW["/webhooks/telegram<br/>(secret-token header)"]
        DGW["discord-gateway<br/>(discord.py, mentions only)"]
        BB["BlueBubbles server<br/>(self-hosted Mac)"]
        IMW["/webhooks/imessage<br/>(shared-secret)"]
    end

    subgraph API["FastAPI · api service"]
        ADP["Channel adapters<br/>→ ChatEvent"]
        REST["REST + SSE<br/>/trips /runs /variants"]
        AUTH["Auth: Telegram Login,<br/>Discord OAuth, magic link"]
    end

    subgraph Async["Async layer"]
        Q[("Redis<br/>arq queue · pub/sub · cache")]
        W["worker service<br/>LangGraph runtime"]
    end

    subgraph LLM["LLM layer (open-weight models)"]
        GROQ["Groq API<br/>gpt-oss-120b · gpt-oss-20b"]
        PG2["Llama Prompt Guard 2<br/>(injection screen)"]
        SELF["Optional: vLLM / Ollama<br/>(same OpenAI-compatible API)"]
    end

    subgraph Data["Data"]
        PG[("Postgres<br/>trips · prefs · variants · votes<br/>LangGraph checkpoints")]
    end

    subgraph Providers["Travel data (read-only tools)"]
        DUF["Duffel<br/>flights"]
        LITE["LiteAPI<br/>hotels"]
        GMP["Google Places / Routes<br/>POIs · hours · transit · ETAs"]
        WX["Open-Meteo<br/>weather"]
        FX["Frankfurter<br/>FX rates"]
    end

    TG --> TGW --> ADP
    DC --> DGW --> ADP
    IM --> BB --> IMW --> ADP
    WEB <--> REST
    ADP --> Q
    REST --> Q
    Q <--> W
    W --> GROQ
    W --> PG2
    W -.-> SELF
    W <--> PG
    REST <--> PG
    W --> DUF & LITE & GMP & WX & FX
    W -- "progress events" --> Q -- "SSE / message edits" --> REST
    ADP -- "outbound replies, cards, polls" --> TG & DC & BB
```

**Why this shape**
- Webhooks only **ack and enqueue** (< 1 s). Planning runs take 30–90 s, so they live in the worker. Chat platforms retry slow webhooks, which would otherwise double-run plans.
- All channels normalise to one `ChatEvent` and render one `OutboundMessage`. The agent graph has no idea which platform it is talking to.
- One LLM client (OpenAI-compatible) points at Groq by default. Swapping `LLM_BASE_URL` to a vLLM or Ollama server runs the same open-weight models self-hosted.
- Every tool is **read-only** (search + price + deep-link, no booking), so a prompt injection can't spend money.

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
    ROUTE --> TRN["Transport Agent<br/>Duffel · Routes transit"]
    ROUTE --> LDG["Lodging Agent<br/>LiteAPI · Places"]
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

## 4. Deployment

```mermaid
flowchart LR
    GH["GitHub main"] -->|Actions: lint · types · tests · evals| CR
    subgraph GCP["Google Cloud Run"]
        CR["api"]
        WK["worker"]
        DG["discord-gateway<br/>(min-instances=1)"]
    end
    GH --> VC["Vercel<br/>Next.js web"]
    CR & WK & DG --> NEON[("Neon Postgres")]
    CR & WK & DG --> UP[("Upstash Redis")]
    MAC["Always-on Mac<br/>BlueBubbles"] -->|webhook| CR
    WK --> GROQ["Groq"]
```

`discord-gateway` keeps a websocket open, so it needs one warm instance. Everything else scales to zero.

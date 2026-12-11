# Wayfare API reference

What the frontend talks to. Request and response shapes are in [openapi.json](openapi.json), generated from the code
(`cd services/api && uv run python -m api.openapi`; CI fails if it's stale). For TypeScript types:
`npx openapi-typescript docs/openapi.json -o apps/web/lib/api-types.ts`.

Base URL: `NEXT_PUBLIC_API_URL` (local: `http://localhost:8000`). JSON in and out, except uploads (multipart) and
PDFs.

## Who can do what

There are no accounts. A trip is opened with one of three credentials:

| Credential | How it's sent | Gives |
|---|---|---|
| **Member key** (bearer secret, one per person per trip) | `X-Trip-Key` header. Over WebSocket, in the first message. | Everything a member can do. Organisers can also rotate the room code, lock the room and remove people. |
| **Share signature** (read-only) | `?sig=` query parameter | View the itinerary only: no chat, names, votes or presence |
| **Room code** (`K7P-2QX`) | `POST /rooms/join` | Exchanged for a new member key |

Keys come back from `POST /trips`, `POST /rooms`, `POST /rooms/join` and `POST /feed/{slug}/use`. The web app stores
them in `localStorage` (`wayfare:key:{trip_id}`) and hands one to another browser through the URL fragment
(`/t/{id}#key=…`), so keys never reach server logs.

## Endpoints

### Start a trip

| Method | Path | Notes |
|---|---|---|
| POST | `/trips` | Solo trip → `{trip_id, key}`; the chat starts with a welcome and quick replies |
| POST | `/rooms` | `{name}` → `{trip_id, key, code}`. A room friends join by code. |
| POST | `/rooms/join` | `{code, name}` → `{trip_id, key}`. Errors: 404 no such code, 409 full (12), 410 code expired (30 idle days), 423 locked |
| POST | `/feed/{slug}/use` | `{name, room, start?}` → `{trip_id, key, code?}`. A copy of a ready-made trip, moved to `start` (default: three weeks out, same weekday) |
| POST | `/me/trips` | `{trips: [{trip_id, key}]}` (≤ 50) → `{trips: [card…], unknown: [trip_id…]}`. Dashboard cards for the keys this browser holds, most recently active first; forget the `unknown` ones. |

### A trip

| Method | Path | Notes |
|---|---|---|
| GET | `/trips/{id}` | Everything the workspace needs: `trip` (title, code, locked), `mode` (`edit` or `view`), `me`, `members`, `messages`, `active_run`, `itinerary` (`{id, version, label, data}`), `variants`, `notes`. Optional `?v=` reads one version. |
| POST | `/trips/{id}/messages` | `{text}` → `{run_id}` (null when no agent turn starts: in a room, only messages that address @wayfare do) |
| GET | `/runs/{run_id}/events?start=N` | Server-sent events for one agent turn, replayable from offset `N` (see Live events) |
| PUT | `/trips/{id}/notes` | `{text, base_version}`. Compare-and-swap; 409 returns the latest text to merge |
| GET | `/trips/{id}/share` | `{url, sig}`: the read-only link |
| GET | `/trips/{id}/pdf` | The active itinerary as a PDF. Rendered once per version, then served from storage. |

### Itinerary canvas

| Method | Path | Notes |
|---|---|---|
| PATCH | `/trips/{id}/itinerary` | `{base_version, op}` → new envelope. Ops: `move_slot`, `update_slot` (time, duration, notes), `remove_slot`, `add_slot` (a place from `/places`), `lock_slot`. A stale `base_version` returns 409 with the latest version. Days re-time instantly (no LLM). |
| GET | `/trips/{id}/itinerary/versions` | History, newest first (the last 50 are kept) |
| POST | `/trips/{id}/itinerary/restore` | `{base_version, version}`: undo, saved as a new version |
| GET | `/trips/{id}/places?q=&day=` | Places to add to a day: OpenStreetMap search near that day's city |

### Group decisions

| Method | Path | Notes |
|---|---|---|
| POST | `/trips/{id}/variants/{itinerary_id}/vote` | Your vote. A majority picks the plan automatically. |
| POST | `/trips/{id}/variants/{itinerary_id}/choose` | Organiser picks directly |

### Room management (organiser)

| Method | Path | Notes |
|---|---|---|
| POST | `/trips/{id}/code` | Rotate the join code (the old one stops working; also restarts the 30-day clock) |
| PUT | `/trips/{id}/lock` | `{locked}`. Locked rooms keep members and chat but refuse joins (423) |
| DELETE | `/trips/{id}/members/{member_id}` | Their key stops working; their open socket gets closed (code 4403) |

### Scrapbook

| Method | Path | Notes |
|---|---|---|
| POST | `/trips/{id}/photos` | Multipart `files` (1–20, ≤ 25 MB each; JPEG, PNG, WebP, HEIC) → `{photo_ids}`. Processed in the background; a `photos` live event fires when they're placed. 507 when the trip (200) or the server's quota is full. |
| GET | `/trips/{id}/scrapbook` | `places` (each with photos and an optional 3D `model`), `unplaced`, `pending`. Photo URLs are signed and reused for about an hour (browser-cacheable); refetch every ~50 min. |
| PATCH | `/trips/{id}/photos/{photo_id}` | `{caption}` and/or a pin: `{place_id}` (snaps to a stop) or `{lat, lng}` |
| DELETE | `/trips/{id}/photos/{photo_id}` | Uploader or organiser |
| GET | `/trips/{id}/scrapbook.pdf` | Photo book PDF, re-rendered only when photos, captions or pins change |
| GET | `/landmarks/{model_id}.glb` | A 3D landmark model (glTF, CC-licensed, credited in `model.attribution`) |

### Ready-made trips (public, cached 5 min)

| Method | Path | Notes |
|---|---|---|
| GET | `/feed?q=&tag=` | `{templates: [card…], tags}`, most used first. Cards have no itinerary bodies. |
| GET | `/feed/{slug}` | Card plus `itinerary` (without its planning context), for the read-only preview |

### Ops

`GET /health` (liveness, never touches the database), `GET /health/db` (touches Postgres once; used by the
keep-alive workflow). Webhooks: `POST /webhooks/telegram`, `/webhooks/discord` (from the relay),
`/webhooks/imessage/{secret}`.

## Live updates

**WebSocket** `GET /trips/{id}/ws`. Send `{"token": key}` or `{"sig": sig}` as the first message within 10 s (bad
credentials: close 4401). Members can send `{"type": "typing"}`. Share-link viewers only receive `itinerary`,
`variants`, `progress`, `done` and `error`.

**SSE** `GET /runs/{run_id}/events` streams one agent turn. Reconnect with `?start=` set to the number of events
already seen; the log is kept for 15 minutes.

| Event `type` | When | Payload |
|---|---|---|
| `message` | A chat message (anyone, or Wayfare) | `id, role, author, member_id, text`, plus `quick_replies`, `error` |
| `progress` | An agent step starts | `step` (e.g. "Timing every stop and route") |
| `itinerary` | A new version (agent, canvas edit, restore) | the envelope `{id, version, label, data}` |
| `variants` / `votes` | Group options appear, a vote lands | variant list / tallies |
| `done` / `error` | The agent turn ends | `text` on error |
| `notes` | Shared doc saved | `text, version` |
| `photos` | Photos processed or edited | refetch `/scrapbook` |
| `presence` | Someone connects or leaves (or a dead connection expires within ~75 s) | `members: [{id, name}]` |
| `typing` | Someone is typing | `member_id, name` |
| `member` / `member_removed` | Someone joins / is removed | `member` / `member_id` |
| `room` | Room locked or unlocked | `locked` |

## Limits

Per member key (or per IP when there's no key), from `api/limits.py`:

| Action | Limit |
|---|---|
| Join a room | 10 / min |
| New trips and rooms | 20 / hour |
| Chat messages | 30 / 10 min |
| Photo uploads | 30 requests / 10 min |
| PDFs | 20 / 10 min |
| Edits, votes, notes, place search, `/me/trips` | 120 / min |

There's also a server-wide `LLM_RUNS_PER_HOUR` and a per-trip hourly cap on agent turns. Past them the chat answers
"try again in a few minutes" instead of failing. A 429 carries `Retry-After`. Errors are
`{"detail": "plain-English reason"}`.

# Wayfare

Multi-agent travel planner you chat with: on the web, or by adding it to a **Telegram, Discord or iMessage** group chat. Everyone drops their budget and vibe; specialist agents (transport, lodging, day planner, scheduler, validator) build timed, budget-checked, day-by-day itineraries, and the group votes on 2–3 variants.

- **Canvas:** the itinerary sits beside the chat, Claude-style, and the group edits it in place.
- **Day maps:** every day's stops and route, with walk / transit / taxi legs picked to fit the budget.
- **Rooms:** create a web room, share the code, plan together live.
- **3D scrapbook:** trip photos pinned on a 3D OpenStreetMap map, with landmarks like the Taj Mahal as real 3D models.
- **PDF export** of any itinerary, trip doc or scrapbook.

**Stack:** Next.js · FastAPI · LangGraph · Groq (open-weight `gpt-oss` models) · Postgres · Redis · Duffel · LiteAPI · MapLibre + OpenStreetMap (3D)

- [Product requirements](docs/PRD.md)
- [System architecture & diagrams](docs/ARCHITECTURE.md)

> Status: design phase. M1 (core planner) is next.

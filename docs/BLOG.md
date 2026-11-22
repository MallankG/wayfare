# Running an AI trip planner in 512 MB: how we manage memory

*What happens when one small container has to hold an API, a background worker and a headless browser, and how
Wayfare stays under the limit.*

---

Wayfare is a group trip planner: you chat with it, a team of AI agents builds day-by-day itineraries, and you can
edit them, pin trip photos to a 3D map and export everything to PDF. It runs on free hosting, and free hosting means
one thing above all: **512 MB of memory**, for everything.

"Everything" turned out to be a lot:

- the web API, handling requests and live connections;
- the background worker that runs the AI planning, processes photos and renders PDFs;
- a headless Chrome, which turns the itinerary page into a PDF;
- a small relay that keeps the Discord bot connected.

This post is about how that fits, and the memory management system that keeps it fitting.

## Step 1: measure under the real limit

The most useful thing I did was stop guessing. I ran the production container with exactly the memory the host
gives it:

```bash
docker run --memory=512m --memory-swap=512m wayfare-api
```

Then I sampled the container's own memory accounting (the cgroup's `memory.stat`) while doing one thing at a time.

One detail mattered a lot: **read anonymous memory, not the total.** The total includes file cache (the Chrome
binary, fonts, libraries), which the kernel can drop under pressure before it kills anything. Anonymous memory is
what actually gets you OOM-killed. My first measurements read the total and looked about 100 MB worse than reality.

| What the container was doing | Memory (anonymous) |
|---|---|
| Idle: API + worker loaded | ~124 MB |
| Rendering a PDF without maps | ~297 MB peak |
| Rendering a PDF with four day maps | **~589 MB peak → killed** |

So the baseline was fine. The problem was peaks.

## Step 2: find what actually costs memory

### The browser and its maps

The PDF is made by opening the same page users see in a headless browser and printing it, so the PDF can never
drift from the app. That page draws a map for each day of the trip, and in a headless browser, maps are drawn by a
software graphics engine.

My first theory was that four maps meant four graphics contexts alive at once. So I changed the print page to draw
**one map at a time**: draw it, take a picture of it, put the picture (plus copies of the map pins) in its place,
destroy the map, then draw the next one.

It was correct, and it barely helped: 589 MB became 586 MB.

A memory-over-time trace showed why. **The first map alone costs about 280 MB**, and the browser keeps that memory
even after the map is destroyed. The cost was fixed, not per map. Browser flags (fewer processes, smaller JavaScript
heaps, other graphics backends) made no measurable difference either.

Once you've measured a fixed cost you can't shrink, the honest fix is to make it optional. On the 512 MB tier, PDFs
are rendered without the day maps (`PDF_MAPS=0`) and include a link to the live maps instead. On a machine with 1 GB
or more, maps go back in with one setting. The one-map-at-a-time code stayed, because it still lowers the peak when
maps are on.

### Photos: three copies of the same image

Uploaded photos are resized, rotated to the right orientation, and stripped of location data before anyone sees
them. The original order of operations was:

1. decode the full photo;
2. rotate it (a full-size copy);
3. convert its colours (another full-size copy);
4. *then* shrink it to 2048 px.

For a 40-megapixel photo, that's roughly **450 MB for a fraction of a second**, enough on its own to kill the
container.

The fix was reordering, not new code:

- **Shrink first, in place.** JPEGs are decoded directly at reduced size, so the full-resolution image never exists
  in memory.
- **Rotate and convert the small copy.**
- **Check the pixel count before decoding**, so a tiny file that claims to be a 50,000 × 50,000 image is rejected
  before it can allocate anything.

### Things that only ever grow

The slower leaks were things that never shrink:

- an in-memory cache of rendered PDFs with no size limit;
- live event logs (each holding a full itinerary) kept for an hour, in a queue store with only 25 MB;
- PDF bytes kept as job results after the API had already read them;
- itinerary history: every drag on the editing canvas saved a full new version, forever;
- stored PDFs: one per version, forever.

None of these would crash anything on day one. All of them would eventually.

## Step 3: the memory management system

Fixing individual bugs isn't enough, because the next feature brings new ones. These are the rules the system now
enforces.

### 1. One heavy job at a time

Background jobs fall into two kinds:

- **Light:** AI planning turns, map lookups. Mostly waiting on the network, so many can run at once.
- **Heavy:** browser renders and full-size photo decodes. Each can take 150–300 MB.

Two heavy jobs at the same moment is what tips 512 MB over. So heavy work goes through a single gate, a semaphore
of size one, while light work runs freely. A PDF click during a photo upload simply waits a second, and the planner
keeps working the whole time.

### 2. Never block the shared process

To fit on one machine, the API and the worker share a process. That has a hidden cost: anything slow and
synchronous in the worker freezes every user's request and live connection. Image decoding now runs on a separate
thread, so a big photo can't stall the event loop that's serving everyone else.

### 3. Every cache has a bound

Caching saves time and network calls, but an unbounded cache is a slow memory leak. Every cache in Wayfare has a
limit and an expiry:

- **Map, route and weather lookups** go through a two-level cache:
  - **Level 1, memory:** a small least-recently-used cache, **capped at 8 MB**, that stores values **compressed**.
    Map data compresses 5–10×, so 8 MB holds a lot, and no single huge response can push everything else out.
  - **Level 2, database:** a persistent cache that survives restarts. Free instances sleep when idle and lose their
    local disk, so without it, the first trip after every wake-up re-downloaded everything. A repeat lookup went from
    **836 ms to 26 ms**. It has its own row cap and prunes expired entries.
- **Rendered PDFs in memory:** at most 8, oldest dropped first.
- **Signed photo links:** at most 5,000, reused while they have an hour left, so browsers keep serving the image
  from their own cache instead of re-downloading it.

### 4. Short lifetimes for transient data

Data that's only needed for a moment gets a short life:

- **Live progress logs:** 15 minutes, long enough for a dropped connection to catch up.
- **Job results:** 60 seconds; they're read immediately.
- **Database connections:** on the smallest box, none are held while idle. Each request opens one and closes it,
  which costs a few milliseconds and saves memory. On roomier hosts, a small pool recycles connections every few
  minutes, so nothing piles up.

### 5. Bounded history and storage

- The last 50 versions of each itinerary are kept (plenty of undo).
- Only the latest PDF per itinerary is stored.
- Photos are capped per trip and in total.

### 6. Back-pressure instead of collapse

When too much arrives at once, it's better to say "busy" than to accept everything and run out of memory:

- The server caps open connections (200) and answers anything beyond that with "busy, try again".
- Every expensive action is rate-limited per user: messages, uploads, PDFs.
- There's a global hourly cap on AI planning runs and a smaller cap per trip, so one busy group can't use them all.
  Past the cap, the chat says "try again in a few minutes" instead of failing.
- Every AI call has an output cap and a timeout, so one runaway response can't hold memory hostage.

### 7. Allocator tuning

Python with background threads can end up with many separate memory arenas, each holding onto freed memory.
Limiting the allocator to two arenas (`MALLOC_ARENA_MAX=2`) keeps freed memory reusable instead of fragmented.

## The result

After all of this, I ran a stress test: a 48-megapixel photo upload and two PDF renders, all at the same moment, in
the 512 MB container.

| | Before | After |
|---|---|---|
| Peak memory (anonymous) | 589 MB → killed | **163 MB** |
| Idle | ~124 MB | ~124 MB |
| Repeat map lookup | 836 ms | **26 ms** |

The container never came close to the limit again.

## What I'd tell anyone fitting a service into a small box

1. **Measure under the real limit, and read the right number.** `--memory=512m` plus anonymous memory found in ten
   minutes what reading code never would have.
2. **Peaks kill you, not averages.** Find the moments where several big things overlap, and stop them overlapping.
3. **Order of operations is a memory decision.** Shrink before you transform.
4. **Every cache needs a bound and an expiry.** Otherwise it's a leak with good intentions.
5. **When a cost is fixed and large, make it optional.** One honest setting beat an afternoon of browser flags.
6. **Say "busy" early.** Back-pressure is a memory feature.

---

## Short versions for posting

**LinkedIn**

> I built Wayfare, an AI group trip planner, to run on free hosting, which means 512 MB of memory for the API,
> the background worker and a headless browser that renders PDFs.
>
> The first stress test peaked at 589 MB and the container was killed. Here's what fixed it:
>
> • Measure under the real limit. Run the container at exactly 512 MB and read *anonymous* memory, not the total
> (file cache made my first numbers look ~100 MB worse than reality).
> • Find the fixed costs. One map in a headless browser costs ~280 MB and isn't given back, so on 512 MB the PDF
> links to live maps instead.
> • Reorder, don't rewrite. Photos were rotated at full size before shrinking: 3 copies of a 40 MP image. Shrinking
> first removed the spike.
> • One heavy job at a time, everything else in parallel.
> • Every cache bounded and compressed, with a persistent second level, so repeat lookups dropped from 836 ms to 26 ms.
> • Back-pressure: rate limits, hourly AI caps and connection limits say "busy" before memory runs out.
>
> Result: the same stress test now peaks at 163 MB. Full write-up 👇

**X thread**

> 1/ My AI trip planner runs on free hosting: 512 MB for an API, a worker and a headless browser. The first stress
> test hit 589 MB and got killed. Here's the memory system that fixed it. 🧵
>
> 2/ Measure under the real limit: `docker run --memory=512m`, and read anonymous memory, not the total. File cache
> made my first numbers ~100 MB worse than reality.
>
> 3/ One map in a headless browser = ~280 MB, never given back. Drawing maps one at a time barely helped (589 → 586).
> Fixed costs get a setting: on 512 MB, PDFs link to live maps.
>
> 4/ Photos were rotated at full size, then shrunk: 3 copies of a 40 MP image, ~450 MB. Shrink first. Same code,
> different order.
>
> 5/ Rules now: one heavy job at a time; every cache bounded and compressed; short lifetimes for transient data; no
> idle DB connections; say "busy" before running out.
>
> 6/ Result: the same stress test peaks at 163 MB, and cached lookups went from 836 ms to 26 ms.

import Link from "next/link";
import { ArrowRight, Send } from "lucide-react";

import Feed from "../Feed";
import { Mark, Poster, Texture, Wordmark } from "../ui/brand";

const RULES = [
  { line: "Agents propose.", detail: "They read the chat, find the places, trains and rooms, and write two or three plans that really differ. They ask only for what's missing." },
  { line: "Code checks.", detail: "Opening hours, travel times, budgets and overlaps are worked out by fixed rules, not guessed by a model. A plan that breaks one is marked." },
  { line: "Friends decide.", human: true, detail: "Everyone gets a vote, and the majority wins. After that anyone can drag, lock or swap a stop, and undo it." },
];

/** The product's three rules, set in type and nothing else. */
export function Rules() {
  return (
    <section data-header="light" className="bg-paper px-6 py-28 md:px-14 md:py-40">
      <div className="mx-auto max-w-6xl">
        <p className="max-w-xl text-lg text-gray-70">That chat ran on three rules. They are the product.</p>
        <div className="mt-12 border-t border-ink">
          {RULES.map((r) => (
            <div key={r.line} className="grid gap-x-12 gap-y-3 border-b border-ink py-8 md:grid-cols-[1.25fr_1fr] md:items-end md:py-10">
              <h2 className={r.human ? "font-serif text-[clamp(2.5rem,7.4vw,6.5rem)] italic leading-[0.95] text-brand" : "text-[clamp(2.75rem,8vw,7rem)] font-bold leading-[0.9] tracking-[-0.035em]"}
                style={r.human ? undefined : { fontVariationSettings: '"wdth" 82' }}>
                {r.line}
              </h2>
              <p className="max-w-md text-lg leading-snug md:pb-2">{r.detail}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

const LINKS = [
  ["Concierge", "hands over everyone's dates, budgets and must-sees", "Route planner"],
  ["Transport", "finds the way there and a bed near the plan", "Lodging"],
  ["Day planner", "picks the stops, then every one gets a time", "Scheduler"],
  ["Validator", "sends back anything closed, late or over budget", "Day planner"],
];

function Agent({ name }: { name: string }) {
  return <span className="inline-flex h-11 items-center justify-center rounded-full bg-ink px-4 text-[15px] font-medium text-paper">{name}</span>;
}

/** Who does what, and the doors into one trip. */
export function Network() {
  return (
    <section data-header="light" className="bg-wash px-6 py-28 md:px-14 md:py-36">
      <div className="mx-auto max-w-6xl">
        <h2 className="max-w-3xl text-[clamp(2rem,4.6vw,4rem)] font-semibold leading-[1.02] tracking-[-0.025em]">
          You talk to one. A whole team does the work.
        </h2>
        <ul className="mt-14 space-y-6 md:space-y-3">
          {LINKS.map(([a, label, b]) => (
            <li key={a + b} className="grid items-center gap-x-4 gap-y-2 md:grid-cols-[11rem_1fr_11rem]">
              <Agent name={a} />
              <span className="relative flex items-center py-1">
                <span aria-hidden className="absolute inset-x-0 top-1/2 border-t-2 border-brand max-md:hidden" />
                <span className="relative mx-auto bg-wash px-3 text-center text-[15px]">{label}</span>
              </span>
              <Agent name={b} />
            </li>
          ))}
        </ul>

        <div className="mt-24 grid items-center gap-12 md:grid-cols-[1fr_1.1fr]">
          <div>
            <h3 className="text-3xl font-semibold leading-tight tracking-[-0.02em] md:text-4xl">Stay in the chat you already have.</h3>
            <p className="mt-4 max-w-md text-lg leading-snug text-gray-70">
              Add Wayfare to Telegram, Discord or iMessage and it plans there. The same trip opens on the web, with maps and editing.
            </p>
          </div>
          <div className="flex flex-col gap-5 sm:flex-row sm:items-end">
            <div className="min-w-0 flex-1 overflow-hidden rounded-2xl border border-line bg-paper">
              <div className="flex items-center gap-1.5 border-b border-line px-3.5 py-2.5">
                {[0, 1, 2].map((i) => <span key={i} aria-hidden className="size-2 rounded-full bg-gray-30" />)}
                <span className="ml-2 truncate text-xs text-gray-70">wayfare / lisbon</span>
              </div>
              <div className="flex items-center gap-3.5 p-4">
                <Poster seed="lisbon-story" label="LIS" className="size-14 shrink-0 overflow-hidden rounded-xl" />
                <div className="min-w-0">
                  <p className="truncate font-semibold leading-tight">Lisbon in May</p>
                  <p className="tabular text-sm text-gray-70">4 days · €760 each</p>
                  <Voting />
                </div>
              </div>
            </div>
            <div className="shrink-0 overflow-hidden rounded-2xl border border-line bg-paper sm:w-64">
              <p className="flex items-center gap-1.5 border-b border-line px-3.5 py-2.5 text-[13px] font-semibold">
                <Send aria-hidden className="size-3.5 text-gray-70" /> Lisbon crew
              </p>
              <div className="flex gap-2.5 p-3.5">
                <Mark size={32} />
                <div className="min-w-0">
                  <p className="flex items-baseline gap-1.5 text-[13px]">
                    <span className="font-semibold">Wayfare</span>
                    <span className="rounded bg-wash px-1 text-[10px] font-medium text-gray-70">bot</span>
                  </p>
                  <p className="mt-0.5 text-[13px] leading-snug">Three plans are up. Which one?</p>
                  <Voting />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function Voting() {
  return (
    <p className="mt-1.5 inline-flex items-center gap-1.5 rounded-full bg-wash px-2.5 py-0.5 text-xs font-medium">
      <span aria-hidden className="size-1.5 rounded-full bg-mark-blue" /> Voting
    </p>
  );
}

export function Ready() {
  return (
    <section data-header="light" className="bg-paper px-6 py-24 md:px-14 md:py-32" aria-labelledby="popular">
      <div className="mx-auto max-w-6xl">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 id="popular" className="max-w-2xl text-[clamp(2rem,4.6vw,4rem)] font-semibold leading-[1.02] tracking-[-0.025em]">No group yet? Take a trip that&apos;s ready.</h2>
          <Link href="/explore" className="flex items-center gap-1.5 text-[15px] font-medium text-brand hover:underline">
            See all <ArrowRight aria-hidden className="size-4" />
          </Link>
        </div>
        <div className="mt-10"><Feed limit={3} /></div>
      </div>
    </section>
  );
}

/** The way in: a full scene in the brand colour, then the credits. */
export function Start() {
  return (
    <>
      <section data-header="brand" className="on-dark relative overflow-hidden bg-brand px-6 py-32 text-accent md:px-14 md:py-44">
        <Texture variant="grain" />
        <div className="relative z-10 mx-auto max-w-6xl">
          <h2 className="max-w-[13ch] text-[clamp(3rem,10vw,9rem)] font-bold leading-[0.88] tracking-[-0.04em]" style={{ fontVariationSettings: '"wdth" 80' }}>
            One chat. Many agents. One trip you all want.
          </h2>
          <div className="mt-12 flex flex-wrap items-center gap-x-8 gap-y-4">
            <Link href="/#start" className="inline-flex h-14 items-center gap-3 rounded-full bg-paper px-8 text-lg font-semibold text-brand transition-colors hover:bg-accent-25">
              Plan a trip <ArrowRight aria-hidden className="size-5" />
            </Link>
            <p className="max-w-sm leading-snug text-paper">No sign-up. Open a room, send the code to your friends, and start talking.</p>
          </div>
        </div>
      </section>
      <footer data-header="dark" className="on-dark relative overflow-hidden bg-ink px-6 py-10 text-gray-30 md:px-14">
        <Texture variant="quiet" />
        <div className="relative z-10 mx-auto flex max-w-6xl flex-wrap items-start justify-between gap-6 text-sm leading-relaxed">
          <Wordmark tone="dark" />
          <p className="max-w-2xl">
            Wayfare plans trips; it doesn&apos;t book them. Prices marked as estimates are estimates. Maps and places come from OpenStreetMap contributors.
          </p>
        </div>
      </footer>
    </>
  );
}

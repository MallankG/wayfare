"use client";

import { useEffect, useState } from "react";

import { ArrowDown } from "lucide-react";

import { useReducedMotion } from "@/lib/motion";

import StartTrip from "./StartTrip";
import { Texture } from "./ui/brand";

const ASK = "6 of us, 4 days in Lisbon in May, under €900 each. Who's planning this?";

/** The ink scene: somewhere in a group chat, a trip is being asked for and nobody is planning it. Wayfare is. */
export default function Hero() {
  const reduced = useReducedMotion();
  const [count, setCount] = useState(0);
  const shown = reduced ? ASK.length : count;
  const done = shown >= ASK.length;

  useEffect(() => {
    if (reduced || count >= ASK.length) return;
    const t = window.setTimeout(() => setCount((c) => c + 1), count === 0 ? 500 : 38);
    return () => window.clearTimeout(t);
  }, [count, reduced]);

  return (
    <section data-header="dark" className="on-dark relative flex min-h-svh flex-col justify-center overflow-hidden bg-ink px-6 py-28 text-paper md:px-14">
      <Texture />
      <div className="relative z-10 mx-auto grid w-full max-w-6xl gap-12 lg:grid-cols-[minmax(0,1fr)_380px] lg:items-end">
        <div>
          <p className="text-base text-gray-30 md:text-lg">Somewhere in a group chat, right now:</p>
          {/* The whole sentence is always there for screen readers; the typing is visual. */}
          <h1 className="sr-only">{ASK}</h1>
          <p
            aria-hidden
            className="mt-5 max-w-[20ch] text-[clamp(2.1rem,5.6vw,4.9rem)] font-medium leading-[1.04] tracking-[-0.02em] text-accent"
            style={{ fontVariationSettings: '"wdth" 88' }}
          >
            {ASK.slice(0, shown)}
            {!done && <span className="caret" />}
            <span className="invisible">{ASK.slice(shown)}</span>
          </p>
          <div className="transition-opacity duration-700" style={{ opacity: done ? 1 : 0 }}>
            <p className="mt-8 max-w-xl text-xl leading-snug text-paper md:text-2xl">
              Wayfare is. A team of AI agents turns the chat into an hour-by-hour plan the whole group votes on and edits
              together.
            </p>
            <p className="mt-6 inline-flex items-center gap-2 text-sm text-gray-30">
              <ArrowDown aria-hidden className="size-4" /> Scroll to see what usually happens instead
            </p>
          </div>
        </div>
        <div id="start" className="msg-in rounded-3xl bg-paper p-5 text-ink" style={{ animationDelay: "300ms" }}>
          <p className="mb-4 text-lg font-semibold tracking-[-0.01em]">Start planning</p>
          <StartTrip />
        </div>
      </div>
    </section>
  );
}

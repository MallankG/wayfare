"use client";

import { useRef } from "react";
import { CalendarX2, FileSpreadsheet, ListChecks } from "lucide-react";

import { useReducedMotion, useScrollStep } from "@/lib/motion";

import { Texture } from "../ui/brand";

type Item = { at: string; tilt: number; wide?: boolean } & (
  | { kind: "chat"; who: string; text: string }
  | { kind: "poll" | "sheet" | "dates"; title: string; note: string }
  | { kind: "sticky"; text: string }
);

// Placed in % of the stage, so the pile survives any screen. `wide` items are left out on phones.
const PILE: Item[] = [
  { kind: "chat", who: "Sam", text: "I'm in!! wait how much is it", at: "left-[34%] top-[12%] md:left-[30%] md:top-[14%]", tilt: -3 },
  { kind: "poll", title: "Lisbon or Porto?", note: "3 votes each. Still.", at: "left-[24%] top-[31%] md:left-[56%] md:top-[18%]", tilt: 4 },
  { kind: "chat", who: "Leo", text: "can't do May actually", at: "left-[8%] top-[44%] md:left-[36%] md:top-[36%]", tilt: 2 },
  { kind: "sheet", title: "TRIP BUDGET v4 (use this one)", note: "Last edited by nobody, 9 days ago", at: "left-[10%] top-[53%] md:left-[62%] md:top-[42%]", tilt: -5 },
  { kind: "chat", who: "Priya", text: "just remember I'm vegetarian 🙂", at: "left-[34%] top-[65%] md:left-[22%] md:top-[54%]", tilt: 3, wide: true },
  { kind: "sticky", text: "ask Tom about his knee. no hills??", at: "left-[46%] top-[62%] md:left-[47%] md:top-[54%]", tilt: 7 },
  { kind: "dates", title: "Dates everyone is free", note: "0 of 31", at: "left-[14%] top-[62%] md:left-[70%] md:top-[64%]", tilt: 5, wide: true },
  { kind: "chat", who: "Maya", text: "so… is anyone booking this?", at: "left-[14%] top-[78%] md:left-[33%] md:top-[72%]", tilt: -2 },
];
const DAYS = [1, 2, 4, 5, 7, 9, 12, 14];
const STEPS = PILE.length + 3; // the pile, then the verdict (2 beats), then the turn

const CARD = "rounded-xl p-3.5 shadow-[0_18px_40px_rgba(0,0,0,0.55)]";
const ICON = { poll: ListChecks, sheet: FileSpreadsheet, dates: CalendarX2 };

function Piece({ item }: { item: Item }) {
  if (item.kind === "chat")
    return (
      <div className="w-max max-w-60">
        <p className="mb-1 pl-3 text-[11px] text-gray-30">{item.who}</p>
        <p className="rounded-2xl rounded-bl-sm bg-[#5c5c5c] px-3.5 py-2 text-[15px] leading-snug text-paper shadow-[0_14px_30px_rgba(0,0,0,0.5)]">{item.text}</p>
      </div>
    );
  if (item.kind === "sticky") return <p className={`${CARD} w-44 rounded-none bg-accent font-serif text-[15px] italic leading-snug text-ink`}>{item.text}</p>;
  const Icon = ICON[item.kind];
  return (
    <div className={`${CARD} w-64 bg-paper text-ink`}>
      <p className="flex items-center gap-2 text-[15px] font-semibold leading-tight">
        <Icon aria-hidden className="size-4 shrink-0 text-gray-70" />
        {item.title}
      </p>
      <p className="mt-1.5 text-[13px] text-gray-70">{item.note}</p>
    </div>
  );
}

/** What happens to the message today: it is buried by the chat. Then the same message goes to Wayfare. */
export default function Chaos() {
  const ref = useRef<HTMLElement>(null);
  const reduced = useReducedMotion();
  const scrolled = useScrollStep(ref, STEPS);

  if (reduced)
    return (
      <section data-header="dark" className="on-dark relative overflow-hidden bg-ink px-6 py-28 text-paper md:px-14">
        <Texture variant="quiet" />
        <div className="relative mx-auto max-w-6xl">
          <h2 className="text-[clamp(2rem,5vw,4.5rem)] font-medium leading-[1.02] tracking-[-0.02em]">Two weeks later, nothing is booked.</h2>
          <ul className="mt-10 flex flex-wrap items-start gap-5">{PILE.map((item, i) => <li key={i}><Piece item={item} /></li>)}</ul>
          <p className="mt-12 text-2xl text-accent">Nobody here is difficult. The group chat is.</p>
        </div>
      </section>
    );

  const count = Math.min(PILE.length, scrolled + 1);
  const verdict = scrolled >= PILE.length;
  const turn = scrolled === STEPS - 1;
  return (
    <section ref={ref} data-header={turn ? "brand" : "dark"} className="relative h-[420vh]" aria-label="What happens in the group chat today">
      <div className={`on-dark sticky top-0 h-svh overflow-hidden text-paper transition-colors duration-700 ${turn ? "bg-brand" : "bg-ink"}`}>
        <Texture variant="quiet" />
        <div className={`absolute left-6 top-24 transition-opacity duration-500 md:left-14 ${verdict ? "opacity-0" : ""}`}>
          <p className="text-sm text-gray-30">Day</p>
          <p className="tabular text-[clamp(4rem,11vw,10rem)] font-bold leading-[0.85] tracking-[-0.04em] text-accent" style={{ fontVariationSettings: '"wdth" 80' }}>
            {DAYS[count - 1]}
          </p>
          <p className="mt-3 text-sm text-gray-30">0 things booked</p>
        </div>
        <ul>
          {PILE.map((item, i) => (
            <li key={i} aria-hidden={i >= count}
              className={`absolute transition-[opacity,transform,filter] duration-700 [transition-timing-function:var(--ease-spring)] ${item.at} ${item.wide ? "max-md:hidden" : ""}`}
              style={{
                opacity: i >= count || turn ? 0 : verdict ? 0.22 : 1,
                filter: verdict ? "blur(3px)" : "none",
                transform: i >= count ? "translateY(-40px) scale(1.12)" : turn ? "translateY(60px) scale(0.6)" : `rotate(${item.tilt}deg)`,
              }}>
              <Piece item={item} />
            </li>
          ))}
        </ul>
        <div className="absolute inset-0 grid place-items-center px-6 text-center md:px-14">
          <p aria-hidden={!verdict || turn} className="col-start-1 row-start-1 max-w-[18ch] text-[clamp(2.25rem,6.4vw,6rem)] font-medium leading-none tracking-[-0.025em] transition-opacity duration-500"
            style={{ opacity: verdict && !turn ? 1 : 0, fontVariationSettings: '"wdth" 88' }}>
            Nobody here is difficult. <em className="font-serif text-accent">The group chat is.</em>
          </p>
          <p aria-hidden={!turn} className="col-start-1 row-start-1 max-w-[16ch] text-[clamp(2.25rem,6.4vw,6rem)] font-medium leading-none tracking-[-0.025em] text-accent transition-opacity duration-700"
            style={{ opacity: turn ? 1 : 0, fontVariationSettings: '"wdth" 88' }}>
            Same message. This time Wayfare is in the chat.
          </p>
        </div>
        <p className={`absolute bottom-6 left-6 text-xs text-gray-30 transition-opacity md:left-14 ${turn ? "opacity-0" : ""}`}>An illustrative group chat. You may recognise it.</p>
      </div>
    </section>
  );
}

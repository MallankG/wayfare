"use client";

import { useState } from "react";
import { BedDouble, CalendarClock, Check, ListChecks, MapPin, MessagesSquare, Route } from "lucide-react";

import { Texture } from "./ui/brand";

const AGENTS = [
  { icon: MessagesSquare, name: "Concierge", job: "Reads everyone's dates, budgets and must-sees", match: /preferences|Understanding/ },
  { icon: Route, name: "Route planner", job: "Places the trip on the map, orders the cities", match: /destinations|city order/ },
  { icon: MapPin, name: "Day planner", job: "Picks sights and restaurants", match: /sights/ },
  { icon: BedDouble, name: "Transport and lodging", job: "Finds the way there and somewhere to sleep", match: /flights|hotels/ },
  { icon: CalendarClock, name: "Scheduler", job: "Times every stop against routes and opening hours", match: /Timing/ },
  { icon: ListChecks, name: "Validator", job: "Checks hours, travel times and budget", match: /checks passed|problem/ },
];

/** Which agent a progress line belongs to, or -1 for lines that aren't about planning ("Thinking"). */
export const agentFor = (step: string | null) => (step ? AGENTS.findIndex((a) => a.match.test(step)) : -1);

/** The right-hand side while a plan is being made. Options are planned in parallel, so a step never moves back. */
export function AgentsAtWork({ step }: { step: string }) {
  const now = agentFor(step);
  const [furthest, setFurthest] = useState(now);
  if (now > furthest) setFurthest(now);
  const at = Math.max(now, furthest);
  return (
    <section className="h-full overflow-auto bg-paper px-6 py-10" aria-label="Planning your trip">
      <div className="mx-auto max-w-xl">
        <h2 className="text-[clamp(2rem,4vw,3.25rem)] font-bold leading-[0.95] tracking-[-0.035em]" style={{ fontVariationSettings: '"wdth" 84' }}>
          Your agents are on it.
        </h2>
        <p role="status" className="mt-3 text-[15px] text-gray-70">{step}…</p>
        <ol className="mt-8">
          {AGENTS.map(({ icon: Icon, name, job }, i) => (
            <li key={name} aria-current={i === at ? "step" : undefined} className="relative flex gap-4 pb-6 last:pb-0">
              {i < AGENTS.length - 1 && (
                <span aria-hidden className={`absolute bottom-0 left-[21px] top-11 w-0.5 transition-colors duration-500 ${i < at ? "bg-brand" : "bg-line"}`} />
              )}
              <span className={`grid size-11 shrink-0 place-items-center rounded-full transition-colors duration-500 ${
                i < at ? "bg-brand text-paper" : i === at ? "thinking-halo bg-brand text-accent" : "border border-line text-gray-70"}`}>
                {i < at ? <Check aria-label="Done" className="size-5" strokeWidth={3} /> : <Icon aria-hidden className="size-5" />}
              </span>
              <span className={`pt-0.5 transition-colors ${i > at ? "text-gray-70" : ""}`}>
                <span className="block text-[17px] font-semibold leading-tight">{name}</span>
                <span className="block text-[15px] text-gray-70">{job}</span>
              </span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const IDEAS = {
  solo: ["5 days in Japan in spring, mid budget", "A slow weekend in Porto with good food", "Rome and Florence by train, first time"],
  group: ["We have 4 days and €600 each", "I'm vegetarian and I love viewpoints", "@wayfare where is warm in March?"],
};

/** The right-hand side before there is anything to show. An idea fills the message box; nothing is sent. */
export function Invitation({ group, onPick }: { group: boolean; onPick?: (text: string) => void }) {
  return (
    <section className="on-dark relative overflow-hidden rounded-3xl bg-brand p-6 text-accent md:p-9">
      <Texture variant="grain" />
      <div className="relative">
        <h2 className="max-w-[12ch] text-[clamp(2.25rem,5vw,4.25rem)] font-bold leading-[0.9] tracking-[-0.035em]" style={{ fontVariationSettings: '"wdth" 82' }}>
          {group ? "Say what you want. All of you." : "Where are we going?"}
        </h2>
        <p className="mt-4 max-w-md text-[15px] leading-snug text-paper">
          {group
            ? "Share your budget, dates and what you love. When everyone has, say “@wayfare plan” for options to vote on."
            : "Tell Wayfare in your own words. You can edit every stop once it's planned."}
        </p>
        {onPick && (
          <ul className="mt-6 flex flex-wrap gap-2">
            {IDEAS[group ? "group" : "solo"].map((idea, i) => (
              <li key={idea}>
                <button type="button" onClick={() => onPick(idea)} style={{ animationDelay: `${i * 60}ms` }}
                  className="chip-in rounded-full border border-accent/50 px-3.5 py-2 text-left text-sm text-paper transition-colors hover:border-accent hover:bg-brand-20">
                  {idea}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

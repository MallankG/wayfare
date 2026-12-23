"use client";

import { useRef } from "react";
import { Check, CircleCheck, Vote } from "lucide-react";

import { useReducedMotion, useScrollStep } from "@/lib/motion";

import { Mark, Poster } from "../ui/brand";
import { Avatar } from "../ui/kit";

type Line =
  | { kind: "me" | "friend" | "wayfare"; who?: string; text: string }
  | { kind: "system"; text: string }
  | { kind: "options" }
  | { kind: "done"; text: string };

const SCRIPT: Line[] = [
  { kind: "me", text: "6 of us, 4 days in Lisbon in May, under €900 each." },
  { kind: "friend", who: "Priya", text: "Vegetarian here. And I want to see Jerónimos Monastery." },
  { kind: "friend", who: "Tom", text: "My knee is still bad. Not too many hills please." },
  { kind: "me", text: "@wayfare plan it" },
  { kind: "wayfare", text: "On it. Six people, four days, €900 cap, vegetarian food every day and short walks." },
  { kind: "system", text: "Finding sights, trains and rooms" },
  { kind: "system", text: "Timing every stop against real routes and opening hours" },
  { kind: "options" },
  { kind: "friend", who: "Priya", text: "Food lover's! Voted." },
  { kind: "system", text: "4 of 6 votes. Food lover's wins." },
  { kind: "me", text: "@wayfare swap Saturday's museum for a garden" },
  { kind: "done", text: "Swapped. Saturday re-timed, still under €900." },
];
const STEPS = ["Asked", "Planning", "Checked", "Voting", "Chosen", "Ready"];
const stepFor = (n: number) => (n >= 12 ? 5 : n >= 10 ? 4 : n >= 8 ? 3 : n >= 7 ? 2 : n >= 5 ? 1 : 0);

function Bubble({ line }: { line: Line }) {
  if (line.kind === "me")
    return <p className="msg-in ml-auto w-fit max-w-[85%] rounded-3xl rounded-br-md bg-brand px-4 py-2.5 text-[15px] leading-snug text-paper md:text-base">{line.text}</p>;
  if (line.kind === "system")
    return <p className="msg-in py-0.5 text-center text-[13px] text-gray-70">{line.text}</p>;
  if (line.kind === "done")
    return (
      <p className="msg-in flex items-center gap-2.5 rounded-2xl bg-wash px-4 py-3 font-semibold">
        <CircleCheck aria-hidden className="size-5 shrink-0 text-mark-olive" /> {line.text}
      </p>
    );
  if (line.kind === "options")
    return (
      <div className="msg-in rounded-2xl border border-line p-3.5">
        <p className="flex items-center gap-1.5 text-xs text-gray-70"><Vote aria-hidden className="size-3.5" /> Three options, one vote each</p>
        <ul className="mt-2 grid grid-cols-3 gap-2">
          {[["Budget-smart", "€540"], ["Balanced", "€710"], ["Food lover's", "€760"]].map(([label, price], i) => (
            <li key={label} className={`rounded-xl border p-2.5 ${i === 2 ? "border-brand bg-brand-tint" : "border-line"}`}>
              <p className="truncate text-[13px]">{label}</p>
              <p className="tabular text-lg font-semibold tracking-[-0.02em]">{price}</p>
            </li>
          ))}
        </ul>
      </div>
    );
  return (
    <div className="msg-in flex max-w-[90%] items-end gap-2.5">
      {line.kind === "wayfare" ? <Mark size={28} /> : <Avatar name={line.who ?? "?"} className="size-7 text-[11px]" />}
      <div>
        <p className="mb-1 pl-1 text-xs text-gray-70">{line.who ?? "Wayfare"}</p>
        <p className="rounded-3xl rounded-bl-md bg-wash px-4 py-2.5 text-[15px] leading-snug md:text-base">{line.text}</p>
      </div>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="grid grid-cols-[6rem_1fr] px-3.5 py-2.5">
      <dt className="text-gray-70">{label}</dt>
      <dd key={value} className={value ? "msg-in" : "text-gray-70"}>{value ?? "Not yet"}</dd>
    </div>
  );
}

/** The same message, handled. Scrolling plays the chat one line at a time; the brief and the stepper follow. */
export default function Story() {
  const ref = useRef<HTMLElement>(null);
  const reduced = useReducedMotion();
  const scrolled = useScrollStep(ref, SCRIPT.length + 1);
  const n = reduced ? SCRIPT.length : Math.min(SCRIPT.length, scrolled + 1);
  const step = stepFor(n);
  const asks = SCRIPT.slice(0, n).filter((l) => l.kind === "me").length;

  return (
    <section ref={ref} data-header="light" aria-label="The same message, handled by Wayfare" className={`relative bg-paper ${reduced ? "" : "h-[520vh]"}`}>
      <div className={`flex flex-col px-6 pb-8 pt-24 md:px-14 ${reduced ? "" : "sticky top-0 h-svh overflow-hidden"}`}>
        <div className="mx-auto flex min-h-0 w-full max-w-6xl flex-1 flex-col">
          <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-3">
            <h2 className="max-w-2xl text-[clamp(1.5rem,3vw,2.5rem)] font-semibold leading-[1.05] tracking-[-0.02em]">
              The same chat, with agents doing the planning.
            </h2>
            <p className="flex items-baseline gap-2 text-gray-70">
              <span className="tabular text-4xl font-bold leading-none text-brand">{asks}</span>
              <span className="text-sm">message{asks === 1 ? "" : "s"} from you so far</span>
            </p>
          </div>

          <p className="mt-5 text-sm md:hidden">
            <span className="font-semibold text-brand">{STEPS[step]}</span>
            <span className="tabular text-gray-70"> · step {step + 1} of {STEPS.length}</span>
          </p>
          <ol className="mt-7 hidden grid-cols-6 md:grid">
            {STEPS.map((label, i) => (
              <li key={label} className="relative" aria-current={i === step ? "step" : undefined}>
                {i > 0 && <span aria-hidden className={`absolute right-1/2 top-[9px] h-0.5 w-full transition-colors duration-500 ${i <= step ? "bg-brand" : "bg-line"}`} />}
                <span aria-hidden className={`relative mx-auto grid size-5 place-items-center rounded-full border-2 transition-colors duration-500 ${i <= step ? "border-brand bg-brand text-paper" : "border-gray-30 bg-paper"}`}>
                  {i < step && <Check className="size-3" strokeWidth={3.5} />}
                </span>
                <p className={`mt-2 text-center text-sm ${i === step ? "font-semibold" : i < step ? "" : "text-gray-70"}`}>{label}</p>
              </li>
            ))}
          </ol>

          <div className="mt-6 grid min-h-0 flex-1 gap-8 md:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
            <div className={`flex min-h-0 flex-col justify-end gap-3 ${reduced ? "" : "overflow-hidden [mask-image:linear-gradient(to_bottom,transparent,black_14%)]"}`}>
              {SCRIPT.slice(0, n).map((line, i) => <Bubble key={i} line={line} />)}
            </div>
            <aside className="hidden md:block" aria-label="Trip brief">
              <div className="rounded-3xl border border-line p-4">
                <div className="flex items-center gap-3.5">
                  <Poster seed="lisbon-story" label="LIS" className="size-16 overflow-hidden rounded-2xl" />
                  <div className="min-w-0">
                    <p className="text-xs text-gray-70">Your group</p>
                    <p className="truncate text-xl font-semibold leading-tight">Lisbon in May</p>
                    <p className="mt-1.5 inline-flex items-center gap-1.5 rounded-full bg-wash px-2.5 py-0.5 text-xs font-medium">
                      <span aria-hidden className={`size-1.5 rounded-full ${step >= 4 ? "bg-mark-olive" : step === 3 ? "bg-mark-blue" : "bg-gray-70"}`} />
                      {STEPS[step]}
                    </p>
                  </div>
                </div>
                <dl className="mt-4 divide-y divide-line overflow-hidden rounded-2xl bg-wash text-[15px]">
                  <Fact label="People" value="6, for 4 days" />
                  <Fact label="Budget" value="€900 each, at most" />
                  <Fact label="Food" value={n >= 2 ? "Vegetarian every day" : null} />
                  <Fact label="Must see" value={n >= 2 ? "Jerónimos Monastery" : null} />
                  <Fact label="Walking" value={n >= 3 ? "Short, few hills" : null} />
                  <Fact label="Plan" value={n >= 10 ? "Food lover's · €760 each" : n >= 8 ? "Three on the table" : null} />
                </dl>
              </div>
              <p className="mt-3 px-1 text-sm leading-snug text-gray-70">
                {step >= 4 ? "Everyone can keep editing it. Each change re-times the day." : "Filled in from the conversation. Nobody opens a spreadsheet."}{" "}
                An illustrative trip.
              </p>
            </aside>
          </div>
        </div>
      </div>
    </section>
  );
}

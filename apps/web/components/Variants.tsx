"use client";

import { useState } from "react";
import { Check } from "lucide-react";

import { choose, vote } from "@/lib/api";
import { money } from "@/lib/format";
import type { Member, Variant } from "@/lib/types";

import { Avatar, ErrorNote, StatusPill, buttonClass } from "./ui/kit";

// Each option gets its own block of colour, so people can say "the green one".
const BLOCK = ["bg-brand text-accent", "bg-accent text-brand-30", "bg-ink text-accent"];

type Props = {
  tripId: string;
  variants: Variant[];
  me: Member | null;
  memberCount: number;
  onChanged: () => void;
};

/** The group's options side by side. Most votes wins automatically; the organiser can also just pick. */
export default function Variants({ tripId, variants, me, memberCount, onChanged }: Props) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cheapest = Math.min(...variants.map((v) => v.total_pp));
  const needed = Math.floor(memberCount / 2) + 1;

  async function act(id: string, fn: typeof vote) {
    setBusy(id);
    setError(null);
    try {
      await fn(tripId, id);
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="h-full overflow-auto bg-wash/60 p-6" aria-label="Plan options">
      <h2 className="text-[clamp(2rem,4vw,3.25rem)] font-bold leading-[0.95] tracking-[-0.035em]" style={{ fontVariationSettings: '"wdth" 84' }}>Pick a plan together</h2>
      <p className="mt-1.5 text-[15px] text-gray-70">
        {needed} of {memberCount} vote{needed > 1 ? "s" : ""} decide it. Everyone&apos;s dietary needs and budget caps
        apply to every option.
      </p>
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        {variants.map((v, i) => {
          const mine = me ? v.votes.includes(me.name) : false;
          return (
            <article key={v.id} style={{ animationDelay: `${i * 80}ms` }} className={`msg-in flex flex-col overflow-hidden rounded-3xl border bg-paper transition-colors ${mine ? "border-brand ring-2 ring-brand-tint" : "border-line hover:border-gray-30"}`}>
              <div className={`flex min-h-32 flex-col justify-between gap-4 p-5 ${BLOCK[i % BLOCK.length]}`}>
                <div className="flex min-h-6 justify-end">
                {v.total_pp === cheapest && variants.length > 1 && (
                  <StatusPill label="Lowest cost" tone="good" />
                )}
                </div>
                <h3 className="text-[1.75rem] font-bold leading-[0.95] tracking-[-0.03em]" style={{ fontVariationSettings: '"wdth" 86' }}>{v.label}</h3>
              </div>
              <div className="flex flex-1 flex-col p-5">
              <p className="tabular text-[2.25rem] font-semibold leading-none tracking-[-0.03em]">
                {money(v.total_pp, v.currency)}
                <span className="text-sm font-normal tracking-normal text-gray-70"> per person</span>
              </p>
              <p className="mt-1.5 text-[13px] text-gray-70">
                {v.days} days · {v.comfort} · {v.pace}
                {v.budget_pp ? ` · cap ${money(v.budget_pp, v.currency)}` : ""}
              </p>
              <ul className="mt-4 flex-1 space-y-1.5 text-[15px] leading-snug">
                {v.highlights.map((h) => (
                  <li key={h} className="flex gap-2"><Check aria-hidden className="mt-0.5 size-4 shrink-0 text-brand" /> {h}</li>
                ))}
              </ul>
              {v.errors > 0 && <StatusPill className="mt-3 self-start" label={`${v.errors} to check`} tone="attention" />}
              {v.votes.length > 0 && (
                <div aria-hidden className="mt-4 flex -space-x-1.5">
                  {v.votes.map((name) => <Avatar key={name} name={name} className="pop-in size-7 text-[10px] ring-2 ring-paper" />)}
                </div>
              )}
              <p className="mt-2 text-xs text-gray-70">
                {v.votes.length ? `Votes: ${v.votes.join(", ")}` : "No votes yet"}
              </p>
              {me && (
                <div className="mt-3 flex gap-2">
                  <button type="button" disabled={!!busy || mine} onClick={() => act(v.id, vote)}
                    className={`${buttonClass("primary")} flex-1`}>
                    {mine ? "Your vote" : busy === v.id ? "Voting…" : "Vote"}
                  </button>
                  {me.role === "organiser" && (
                    <button type="button" disabled={!!busy} onClick={() => act(v.id, choose)}
                      className={buttonClass("secondary")}>
                      Choose
                    </button>
                  )}
                </div>
              )}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

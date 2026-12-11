"use client";

import { useState } from "react";

import { choose, vote } from "@/lib/api";
import { money } from "@/lib/format";
import type { Member, Variant } from "@/lib/types";

import { ErrorNote, StatusPill, buttonClass } from "./ui/kit";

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
      <h2 className="text-[clamp(1.5rem,2.6vw,2rem)] font-semibold leading-[1.05] tracking-[-0.025em]">Pick a plan together</h2>
      <p className="mt-1.5 text-[15px] text-gray-70">
        {needed} of {memberCount} vote{needed > 1 ? "s" : ""} decide it. Everyone&apos;s dietary needs and budget caps
        apply to every option.
      </p>
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
      <div className="mt-6 grid gap-4 xl:grid-cols-3">
        {variants.map((v, i) => {
          const mine = me ? v.votes.includes(me.name) : false;
          return (
            <article key={v.id} style={{ animationDelay: `${i * 80}ms` }} className={`msg-in flex flex-col rounded-3xl border bg-paper p-5 transition-colors ${mine ? "border-harbor ring-2 ring-harbor-tint" : "border-line hover:border-gray-30"}`}>
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[17px] font-semibold tracking-[-0.01em]">{v.label}</h3>
                {v.total_pp === cheapest && variants.length > 1 && (
                  <StatusPill label="Lowest cost" tone="good" />
                )}
              </div>
              <p className="tabular mt-2 text-[2rem] font-semibold leading-none tracking-[-0.03em]">
                {money(v.total_pp, v.currency)}
                <span className="text-sm font-normal text-gray-70"> per person</span>
              </p>
              <p className="text-xs text-gray-70">
                {v.days} days · {v.comfort} · {v.pace}
                {v.budget_pp ? ` · cap ${money(v.budget_pp, v.currency)}` : ""}
              </p>
              <ul className="mt-3 flex-1 space-y-1 text-sm text-ink/80">
                {v.highlights.map((h) => (
                  <li key={h}>• {h}</li>
                ))}
              </ul>
              {v.errors > 0 && <StatusPill className="mt-3 self-start" label={`${v.errors} to check`} tone="attention" />}
              <p className="mt-3 text-xs text-gray-70">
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
            </article>
          );
        })}
      </div>
    </section>
  );
}

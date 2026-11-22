"use client";

import { useState } from "react";

import { choose, vote } from "@/lib/api";
import { money } from "@/lib/format";
import type { Member, Variant } from "@/lib/types";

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
    <section className="h-full overflow-auto bg-slate-50 p-5" aria-label="Plan options">
      <h2 className="text-lg font-semibold text-slate-900">Pick a plan together</h2>
      <p className="mt-1 text-sm text-slate-500">
        {needed} of {memberCount} vote{needed > 1 ? "s" : ""} decide it. Everyone&apos;s dietary needs and budget caps
        apply to every option.
      </p>
      {error && <p className="mt-2 text-sm text-rose-600">{error}</p>}
      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        {variants.map((v) => {
          const mine = me ? v.votes.includes(me.name) : false;
          return (
            <article key={v.id} className={`flex flex-col rounded-2xl border bg-white p-4 shadow-sm ${mine ? "border-indigo-400 ring-2 ring-indigo-100" : "border-slate-200"}`}>
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="font-semibold text-slate-900">{v.label}</h3>
                {v.total_pp === cheapest && variants.length > 1 && (
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">lowest cost</span>
                )}
              </div>
              <p className="mt-1 text-2xl font-semibold tabular-nums">
                {money(v.total_pp, v.currency)}
                <span className="text-sm font-normal text-slate-500"> per person</span>
              </p>
              <p className="text-xs text-slate-500">
                {v.days} days · {v.comfort} · {v.pace}
                {v.budget_pp ? ` · cap ${money(v.budget_pp, v.currency)}` : ""}
              </p>
              <ul className="mt-3 flex-1 space-y-1 text-sm text-slate-700">
                {v.highlights.map((h) => (
                  <li key={h}>• {h}</li>
                ))}
              </ul>
              {v.errors > 0 && <p className="mt-2 text-xs text-amber-700">⚠ {v.errors} thing(s) to check</p>}
              <p className="mt-3 text-xs text-slate-500">
                {v.votes.length ? `Votes: ${v.votes.join(", ")}` : "No votes yet"}
              </p>
              {me && (
                <div className="mt-3 flex gap-2">
                  <button type="button" disabled={!!busy || mine} onClick={() => act(v.id, vote)}
                    className="flex-1 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
                    {mine ? "Your vote ✓" : busy === v.id ? "Voting…" : "Vote"}
                  </button>
                  {me.role === "organiser" && (
                    <button type="button" disabled={!!busy} onClick={() => act(v.id, choose)}
                      className="rounded-lg border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50 disabled:opacity-50">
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

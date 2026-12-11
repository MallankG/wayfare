"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { myTrips } from "@/lib/api";
import { dayLabel, money } from "@/lib/format";
import type { MyTrip } from "@/lib/types";

function ago(iso: string) {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return days < 30 ? `${days} d ago` : new Date(iso).toLocaleDateString();
}

/** "Pick up where you left off": the trips this browser holds keys for. Renders nothing for a first visit. */
export default function MyTrips() {
  const [trips, setTrips] = useState<MyTrip[] | null>(null);

  useEffect(() => {
    myTrips().then(setTrips, () => setTrips([])); // the API being down shouldn't break the home page
  }, []);

  if (!trips?.length) return null;
  return (
    <section className="mt-12" aria-labelledby="your-trips">
      <h2 id="your-trips" className="text-xl font-semibold text-slate-900">Your trips</h2>
      <p className="mt-1 text-sm text-slate-600">Trips you&apos;ve started or joined in this browser.</p>
      <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {trips.map((t) => (
          <li key={t.trip_id}>
            <Link href={`/t/${t.trip_id}`}
              className="group flex h-full flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-semibold text-slate-900 group-hover:text-indigo-700">
                  {t.destinations.length ? t.destinations.map((d) => d.split(",")[0]).join(" → ") : t.title}
                </h3>
                {t.voting ? (
                  <span className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">Voting</span>
                ) : t.room ? (
                  <span className="shrink-0 rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                    Room · {t.members}
                  </span>
                ) : null}
              </div>
              <p className="mt-1 text-sm text-slate-600">
                {t.start && t.end ? `${dayLabel(t.start)} – ${dayLabel(t.end)}` : "Not planned yet"}
                {t.total_pp != null && t.currency ? ` · ${money(t.total_pp, t.currency)} pp` : ""}
              </p>
              <p className="mt-auto pt-3 text-xs text-slate-400">
                You&apos;re {t.you.role === "organiser" ? "organising" : `in as ${t.you.name}`} · active {ago(t.last_active)}
              </p>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

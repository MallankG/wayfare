"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { myTrips } from "@/lib/api";
import { dayLabel, money } from "@/lib/format";
import type { MyTrip } from "@/lib/types";

import { Poster } from "./ui/brand";
import { StatusPill } from "./ui/kit";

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
    <section className="msg-in mt-14" aria-labelledby="your-trips">
      <h2 id="your-trips" className="text-[clamp(1.5rem,2.6vw,2rem)] font-semibold tracking-[-0.025em]">Your trips</h2>
      <p className="mt-1 text-[15px] text-gray-70">Trips you&apos;ve started or joined in this browser.</p>
      <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {trips.map((t) => (
          <li key={t.trip_id}>
            <Link href={`/t/${t.trip_id}`}
              className="lift group flex h-full items-start gap-3.5 rounded-3xl border border-line bg-paper p-3.5 hover:border-gray-70">
              <Poster seed={t.trip_id} label={(t.destinations[0] ?? t.title).split(",")[0].replace(/[^A-Za-z ]/g, "").split(" ").filter(Boolean).map((w) => w[0]).join("").slice(0, 2).toUpperCase() || "W"} className="size-16 shrink-0 overflow-hidden rounded-2xl" />
              <div className="flex min-w-0 flex-1 flex-col self-stretch">
              <div className="flex items-start justify-between gap-2">
                <h3 className="truncate font-semibold tracking-[-0.01em]">
                  {t.destinations.length ? t.destinations.map((d) => d.split(",")[0]).join(" → ") : t.title}
                </h3>
                {t.voting ? (
                  <StatusPill label="Voting" tone="attention" />
                ) : t.room ? (
                  <StatusPill label={`Room · ${t.members}`} tone="review" />
                ) : null}
              </div>
              <p className="mt-1 text-sm text-gray-70">
                {t.start && t.end ? `${dayLabel(t.start)} – ${dayLabel(t.end)}` : "Not planned yet"}
                {t.total_pp != null && t.currency ? ` · ${money(t.total_pp, t.currency)} pp` : ""}
              </p>
              <p className="mt-auto pt-2 text-xs text-gray-70">
                You&apos;re {t.you.role === "organiser" ? "organising" : `in as ${t.you.name}`} · active {ago(t.last_active)}
              </p>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

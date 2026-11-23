"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiError, getTemplate, setKey, startFromTemplate } from "@/lib/api";
import { money } from "@/lib/format";
import type { TemplateDetail } from "@/lib/types";

const Canvas = dynamic(() => import("./Canvas"), { ssr: false });

/** A ready-made trip: look through it, then make it yours (solo or with friends, on your dates). */
export default function TemplateView() {
  const { slug } = useParams<{ slug: string }>();
  const router = useRouter();
  const [t, setT] = useState<TemplateDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const [name, setName] = useState("");
  const [start, setStart] = useState("");
  const [busy, setBusy] = useState<"solo" | "room" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getTemplate(slug).then(setT, () => setMissing(true));
  }, [slug]);

  async function use(room: boolean) {
    if (room && !name.trim()) {
      setError("Add your name so friends know who's in the room.");
      return;
    }
    setBusy(room ? "room" : "solo");
    setError(null);
    try {
      const res = await startFromTemplate(slug, { name: name.trim() || "You", room, start: start || undefined });
      setKey(res.trip_id, res.key);
      router.push(`/t/${res.trip_id}`);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 429
          ? "Too many new trips from here. Wait a little and try again."
          : e instanceof ApiError && e.status === 422
            ? "Pick a start date within the next year."
            : "Couldn't start the trip. Is the Wayfare API reachable?",
      );
      setBusy(null);
    }
  }

  if (missing) {
    return (
      <main className="mx-auto w-full max-w-3xl flex-1 px-6 py-16">
        <p className="text-slate-600">That trip isn&apos;t in the feed any more.</p>
        <Link href="/explore" className="mt-3 inline-block text-sm font-medium text-indigo-600">← All ready-made trips</Link>
      </main>
    );
  }
  if (!t) return <main className="grid flex-1 place-items-center text-sm text-slate-400">Loading…</main>;

  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10); // local date
  return (
    <main className="flex min-h-0 flex-1 flex-col lg:flex-row">
      <aside className="w-full shrink-0 space-y-5 border-b border-slate-200 bg-white p-6 lg:w-96 lg:border-b-0 lg:border-r">
        <Link href="/explore" className="text-sm font-medium text-indigo-600">← Ready-made trips</Link>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{t.title}</h1>
          <p className="mt-2 text-sm text-slate-600">{t.summary}</p>
          <p className="mt-3 text-sm text-slate-500">
            {t.days} days · {t.destinations.join(" → ")} · {t.comfort} · {t.pace}
            <br />
            <span className="font-medium text-slate-800">{money(t.total_pp, t.currency)} per person</span>, travel and
            hotels included
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {t.tags.map((tag) => <span key={tag} className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-600">{tag}</span>)}
          </div>
        </div>

        <form className="space-y-3 rounded-2xl bg-slate-50 p-4" onSubmit={(e) => { e.preventDefault(); use(false); }}>
          <h2 className="font-semibold text-slate-900">Make it yours</h2>
          <label className="block text-sm text-slate-700">
            Start date
            <input type="date" value={start} min={today} onChange={(e) => setStart(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm" />
            <span className="mt-1 block text-xs text-slate-500">Optional. Every day, train and hotel moves with it.</span>
          </label>
          <label className="block text-sm text-slate-700">
            Your name
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} placeholder="Needed for a group room"
              className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm" />
          </label>
          <div className="flex gap-2">
            <button type="submit" disabled={busy !== null}
              className="flex-1 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50">
              {busy === "solo" ? "Starting…" : "Use this plan"}
            </button>
            <button type="button" onClick={() => use(true)} disabled={busy !== null}
              className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50">
              {busy === "room" ? "Starting…" : "Plan with friends"}
            </button>
          </div>
          {error && <p className="text-xs text-rose-600">{error}</p>}
          <p className="text-xs text-slate-500">
            You get your own copy: drag stops, lock favourites, or tell Wayfare &ldquo;make it cheaper&rdquo;.
          </p>
        </form>
      </aside>
      <div className="min-h-[70vh] min-w-0 flex-1 lg:min-h-0">
        <Canvas tripId="" envelope={{ id: t.slug, version: 1, data: t.itinerary }} onChange={() => {}} readOnly preview />
      </div>
    </main>
  );
}

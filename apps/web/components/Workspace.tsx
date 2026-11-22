"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApiError, getKey, getTrip, setKey } from "@/lib/api";
import type { ItineraryEnvelope, TripView } from "@/lib/types";

import Canvas from "./Canvas";
import Chat from "./Chat";

/** `/t/[id]`: chat on the left, canvas on the right. `/share/[id]?sig=`: the canvas alone, read-only. */
export default function Workspace({ shared = false }: { shared?: boolean }) {
  const { id } = useParams<{ id: string }>();
  const sig = useSearchParams().get("sig");
  const [view, setView] = useState<TripView | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    // `/t/{id}#key=…` hands the edit key to a new browser without it ever reaching a server log.
    if (typeof window !== "undefined" && window.location.hash.startsWith("#key=")) {
      setKey(id, decodeURIComponent(window.location.hash.slice(5)));
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    const request = !shared && !getKey(id) ? Promise.reject(new ApiError(403, "no key")) : getTrip(id, shared ? sig : null);
    return request.then(setView, (e: unknown) =>
      setError(
        e instanceof ApiError && e.status === 403
          ? shared ? "This share link isn't valid." : "This trip was created in another browser. Ask its owner for a share link."
          : e instanceof ApiError && e.status === 404 ? "Trip not found." : "Couldn't reach Wayfare. Is the API running?",
      ),
    );
  }, [id, sig, shared]);

  useEffect(() => {
    load();
  }, [load]);

  const setEnvelope = useCallback((e: ItineraryEnvelope) => setView((v) => (v ? { ...v, itinerary: e } : v)), []);

  if (error)
    return (
      <main className="grid flex-1 place-items-center p-8 text-center">
        <div>
          <p className="text-slate-700">{error}</p>
          <Link href="/" className="mt-3 inline-block text-indigo-600 hover:underline">Plan a new trip</Link>
        </div>
      </main>
    );
  if (!view) return <main className="grid flex-1 place-items-center text-sm text-slate-400">Loading…</main>;

  const readOnly = view.mode !== "edit";
  return (
    <main className="flex h-dvh flex-col">
      <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-2.5">
        <Link href="/" className="font-semibold tracking-tight text-slate-900">Wayfare</Link>
        <span className="text-sm text-slate-400">/</span>
        <span className="truncate text-sm text-slate-600">{view.trip.title}</span>
        {readOnly && <span className="ml-auto rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-600">Read-only</span>}
      </header>
      <div className={`grid min-h-0 flex-1 ${readOnly ? "" : "lg:grid-cols-[400px_minmax(0,1fr)]"}`}>
        {!readOnly && (
          <div className="min-h-0 max-lg:h-[45dvh]">
            <Chat key={view.active_run ?? "idle"} tripId={id} messages={view.messages} activeRun={view.active_run} onRunFinished={load} />
          </div>
        )}
        <div className="min-h-0">
          {view.itinerary ? (
            <Canvas tripId={id} envelope={view.itinerary} onChange={setEnvelope} readOnly={readOnly} sig={shared ? sig : null} />
          ) : (
            <div className="grid h-full place-items-center bg-slate-50 p-8 text-center text-sm text-slate-500">
              <div>
                <p className="text-base font-medium text-slate-700">Your itinerary will appear here</p>
                <p className="mt-1">Tell Wayfare where you want to go. You can edit every stop once it&apos;s planned.</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

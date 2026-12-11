"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApiError, forgetKey, getKey, getTrip, setKey } from "@/lib/api";
import type { ItineraryEnvelope, TripView } from "@/lib/types";
import { useRoom } from "@/lib/useRoom";

import Canvas from "./Canvas";
import Chat from "./Chat";
import Notes from "./Notes";
import RoomMenu from "./RoomMenu";
import Variants from "./Variants";

/** `/t/[id]`: chat on the left, canvas (or the group's options) on the right. `/share/[id]?sig=`: read-only. */
export default function Workspace({ shared = false }: { shared?: boolean }) {
  const { id } = useParams<{ id: string }>();
  const sig = useSearchParams().get("sig");
  const [view, setView] = useState<TripView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  const load = useCallback(() => {
    // `/t/{id}#key=…` hands the edit key to a new browser without it ever reaching a server log.
    if (typeof window !== "undefined" && window.location.hash.startsWith("#key=")) {
      setKey(id, decodeURIComponent(window.location.hash.slice(5)));
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    const held = !shared && !!getKey(id);
    const request = !shared && !held ? Promise.reject(new ApiError(403, "no key")) : getTrip(id, shared ? sig : null);
    return request.then(setView, (e: unknown) => {
      if (e instanceof ApiError && e.status === 403 && held) forgetKey(id); // refused key: removed from the room
      setError(
        e instanceof ApiError && e.status === 403
          ? shared
            ? "This share link isn't valid."
            : held
              ? "Your link to this trip no longer works. You may have been removed; ask the organiser for a new invite."
              : "This trip was created in another browser. Ask its owner for a share link."
          : e instanceof ApiError && e.status === 404 ? "Trip not found." : "Couldn't reach Wayfare. Is the API running?",
      );
    });
  }, [id, sig, shared]);

  useEffect(() => {
    load();
  }, [load]);

  const room = useRoom(id, !!view, load, shared ? sig : null);
  const setEnvelope = useCallback((e: ItineraryEnvelope) => setView((v) => (v ? { ...v, itinerary: e } : v)), []);
  useEffect(() => {
    if (room.removed && !shared) forgetKey(id);
  }, [room.removed, shared, id]);

  if (room.removed && !shared)
    return (
      <main className="grid flex-1 place-items-center p-8 text-center">
        <div>
          <p className="font-medium text-slate-800">You&apos;ve been removed from this room.</p>
          <p className="mt-1 text-sm text-slate-500">Ask the organiser for a new invite if that was a mistake.</p>
          <Link href="/" className="mt-3 inline-block text-indigo-600 hover:underline">Back to Wayfare</Link>
        </div>
      </main>
    );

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
  const group = view.members.length > 1 || !!view.trip.code;
  const online = new Set(room.presence.map((p) => p.id));

  return (
    <main className="flex h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-4 py-2.5">
        <Link href="/" className="font-semibold tracking-tight text-slate-900">Wayfare</Link>
        <span className="text-sm text-slate-400">/</span>
        <span className="truncate text-sm text-slate-600">{view.trip.title}</span>
        {view.trip.code && (
          <RoomMenu tripId={id} code={view.trip.code} locked={view.trip.locked} me={view.me} members={view.members}
            online={online} onChanged={load} />
        )}
        <div className="ml-auto flex items-center gap-1.5" aria-label="People in this trip">
          {view.members.map((m) => (
            <span key={m.id} title={`${m.name}${online.has(m.id) ? " (online)" : ""}`}
              className={`relative grid h-7 w-7 place-items-center rounded-full text-xs font-semibold ${m.id === view.me?.id ? "bg-indigo-600 text-white" : "bg-slate-200 text-slate-700"}`}>
              {m.name.slice(0, 1).toUpperCase()}
              {online.has(m.id) && <span className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-emerald-500 ring-2 ring-white" />}
            </span>
          ))}
          {readOnly && <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-600">Read-only</span>}
        </div>
      </header>
      <div className={`grid min-h-0 flex-1 ${readOnly ? "" : "lg:grid-cols-[400px_minmax(0,1fr)]"}`}>
        {!readOnly && (
          <div className="min-h-0 max-lg:h-[45dvh]">
            <Chat key={view.active_run ?? "idle"} tripId={id} messages={view.messages} activeRun={view.active_run}
              meId={view.me?.id} group={group} remoteStep={room.remoteStep}
              typing={room.typing.filter((n) => n !== view.me?.name)} onTyping={room.sendTyping} draft={draft} setDraft={setDraft} onRunFinished={load} />
          </div>
        )}
        <div className="min-h-0">
          {view.variants.length > 0 ? (
            <Variants tripId={id} variants={view.variants} me={view.me} memberCount={Math.max(view.members.length, 1)}
              onChanged={load} />
          ) : view.itinerary ? (
            <Canvas tripId={id} envelope={view.itinerary} onChange={setEnvelope} readOnly={readOnly}
              sig={shared ? sig : null} notes={view.notes} photosKey={room.photosKey} />
          ) : (
            <div className="h-full overflow-auto bg-slate-50 p-8">
              <div className="mx-auto mb-8 max-w-xl text-center text-sm text-slate-500">
                <p className="text-base font-medium text-slate-700">Your itinerary will appear here</p>
                <p className="mt-1">
                  {group
                    ? "Everyone can share their budget, dates and what they love. Say “@wayfare plan” for options to vote on."
                    : "Tell Wayfare where you want to go. You can edit every stop once it's planned."}
                </p>
              </div>
              {group && <Notes tripId={id} notes={view.notes} readOnly={readOnly} />}
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

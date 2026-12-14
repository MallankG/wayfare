"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Map as MapIcon, MessagesSquare } from "lucide-react";

import { ApiError, forgetKey, getKey, getTrip, setKey } from "@/lib/api";
import type { ItineraryEnvelope, TripView } from "@/lib/types";
import { useRoom } from "@/lib/useRoom";

import Canvas from "./Canvas";
import Chat from "./Chat";
import Notes from "./Notes";
import RoomMenu from "./RoomMenu";
import { Mark } from "./ui/brand";
import { Avatar, ListSkeleton, StatusPill } from "./ui/kit";
import Variants from "./Variants";

/** `/t/[id]`: chat on the left, canvas (or the group's options) on the right. `/share/[id]?sig=`: read-only. */
export default function Workspace({ shared = false }: { shared?: boolean }) {
  const { id } = useParams<{ id: string }>();
  const sig = useSearchParams().get("sig");
  const [view, setView] = useState<TripView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [pane, setPane] = useState<"chat" | "plan" | null>(null); // phones show one at a time; null = not chosen yet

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
          <p className="font-medium text-ink">You&apos;ve been removed from this room.</p>
          <p className="mt-1 text-sm text-gray-70">Ask the organiser for a new invite if that was a mistake.</p>
          <Link href="/" className="mt-3 inline-block text-harbor hover:underline">Back to Wayfare</Link>
        </div>
      </main>
    );

  if (error)
    return (
      <main className="grid flex-1 place-items-center p-8 text-center">
        <div>
          <p className="text-ink/80">{error}</p>
          <Link href="/" className="mt-3 inline-block text-harbor hover:underline">Plan a new trip</Link>
        </div>
      </main>
    );
  if (!view)
    return (
      <main className="mx-auto w-full max-w-3xl flex-1 px-5 py-24">
        <ListSkeleton rows={4} />
      </main>
    );

  const readOnly = view.mode !== "edit";
  const group = view.members.length > 1 || !!view.trip.code;
  const shown = pane ?? (view.itinerary || view.variants.length > 0 ? "plan" : "chat");
  const online = new Set(room.presence.map((p) => p.id));

  return (
    <main className="flex h-dvh flex-col">
      <header className="z-30 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-paper/90 px-4 backdrop-blur">
        <Link href="/" aria-label="Wayfare, home"><Mark size={30} /></Link>
        <span aria-hidden className="h-5 w-px bg-line" />
        <span className="min-w-0 truncate text-[15px] font-semibold tracking-[-0.01em]">{view.trip.title}</span>
        {view.trip.code && (
          <RoomMenu tripId={id} code={view.trip.code} locked={view.trip.locked} me={view.me} members={view.members}
            online={online} onChanged={load} />
        )}
        <div className="ml-auto flex items-center -space-x-1.5" aria-label="People in this trip">
          {view.members.slice(0, 6).map((m) => (
            <span key={m.id} title={`${m.name}${online.has(m.id) ? " (online)" : ""}`} className="relative rounded-full ring-2 ring-paper">
              <Avatar name={m.name} tone={m.id === view.me?.id ? "harbor" : "ink"} className="size-8 text-[11px]" />
              {online.has(m.id) && <span className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full bg-mark-olive ring-2 ring-paper" />}
            </span>
          ))}
          {view.members.length > 6 && (
            <span className="tabular grid size-8 place-items-center rounded-full bg-wash text-[11px] font-semibold ring-2 ring-paper">+{view.members.length - 6}</span>
          )}
        </div>
        {readOnly && <StatusPill label="Read-only" tone="neutral" />}
      </header>
      <div className={`grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] ${readOnly ? "" : "lg:grid-cols-[400px_minmax(0,1fr)]"}`}>
        {!readOnly && (
          <div className={`min-h-0 ${shown === "chat" ? "" : "max-lg:hidden"}`}>
            <Chat key={view.active_run ?? "idle"} tripId={id} messages={view.messages} activeRun={view.active_run}
              meId={view.me?.id} group={group} remoteStep={room.remoteStep}
              typing={room.typing.filter((n) => n !== view.me?.name)} onTyping={room.sendTyping} draft={draft} setDraft={setDraft} onRunFinished={load} />
          </div>
        )}
        <div className={`min-h-0 min-w-0 ${readOnly || shown === "plan" ? "" : "max-lg:hidden"}`}>
          {view.variants.length > 0 ? (
            <Variants tripId={id} variants={view.variants} me={view.me} memberCount={Math.max(view.members.length, 1)}
              onChanged={load} />
          ) : view.itinerary ? (
            <Canvas tripId={id} envelope={view.itinerary} onChange={setEnvelope} readOnly={readOnly}
              sig={shared ? sig : null} notes={view.notes} photosKey={room.photosKey} />
          ) : (
            <div className="h-full overflow-auto bg-wash p-8">
              <div className="mx-auto mb-8 max-w-xl text-center text-sm text-gray-70">
                <p className="text-base font-medium text-ink/80">Your itinerary will appear here</p>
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
      {!readOnly && (
        <nav aria-label="Chat or plan" className="flex shrink-0 justify-center border-t border-line bg-paper px-4 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-2 lg:hidden">
          <div className="flex gap-1 rounded-full bg-ink p-1">
            {([["chat", "Chat", MessagesSquare], ["plan", view.variants.length > 0 ? "Vote" : "Plan", MapIcon]] as const).map(([id_, label, Icon]) => (
              <button key={id_} type="button" aria-pressed={shown === id_} onClick={() => setPane(id_)}
                className={`flex h-10 items-center gap-2 rounded-full px-5 text-sm font-medium transition-colors ${shown === id_ ? "bg-sun text-ink" : "text-gray-30"}`}>
                <Icon aria-hidden className="size-4" /> {label}
              </button>
            ))}
          </div>
        </nav>
      )}
    </main>
  );
}

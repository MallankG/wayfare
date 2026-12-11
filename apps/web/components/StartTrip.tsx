"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError, createRoom, createTrip, joinRoom, setKey } from "@/lib/api";

type Mode = "solo" | "room" | "join";

/** Start planning alone, open a room for friends, or join one with its code. */
export default function StartTrip({ initialCode = "" }: { initialCode?: string }) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(initialCode ? "join" : "solo");
  const [name, setName] = useState("");
  const [code, setCode] = useState(initialCode);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function go() {
    setBusy(true);
    setError(null);
    try {
      const res = mode === "solo" ? await createTrip() : mode === "room" ? await createRoom(name.trim()) : await joinRoom(code.trim(), name.trim());
      setKey(res.trip_id, res.key);
      router.push(`/t/${res.trip_id}`);
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404
          ? "No room with that code. Check it with whoever invited you."
          : e instanceof ApiError && e.status === 429
            ? "Too many tries. Wait a minute and try again."
            : e instanceof ApiError && e.status === 409
              ? "That room is full."
              : e instanceof ApiError && e.status === 410
                ? "That code has expired. Ask whoever invited you for a new one."
                : e instanceof ApiError && e.status === 423
                  ? "That room is locked right now. Ask the organiser to unlock it."
              : "Couldn't reach the Wayfare API. Is it running?",
      );
      setBusy(false);
    }
  }

  const needsName = mode !== "solo";
  const ready = mode === "solo" || (name.trim() && (mode === "room" || code.trim().length >= 6));

  return (
    <div className="max-w-md">
      <div className="flex gap-1 rounded-xl bg-slate-100 p-1 text-sm" role="tablist" aria-label="How do you want to plan?">
        {([["solo", "Just me"], ["room", "With friends"], ["join", "Join a room"]] as [Mode, string][]).map(([m, label]) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
            className={`flex-1 rounded-lg px-3 py-2 ${mode === m ? "bg-white font-medium text-slate-900 shadow-sm" : "text-slate-600"}`}>
            {label}
          </button>
        ))}
      </div>
      <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); if (ready) go(); }}>
        {mode === "join" && (
          <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="Room code, e.g. K7P-2QX"
            aria-label="Room code" maxLength={12} autoComplete="off"
            className="w-full rounded-xl border border-slate-200 px-4 py-3 font-mono text-base tracking-widest focus:border-indigo-300 focus:outline-none" />
        )}
        {needsName && (
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" aria-label="Your name"
            maxLength={40} className="w-full rounded-xl border border-slate-200 px-4 py-3 text-base focus:border-indigo-300 focus:outline-none" />
        )}
        <button type="submit" disabled={busy || !ready}
          className="w-full rounded-xl bg-indigo-600 px-5 py-3 text-base font-medium text-white shadow-sm hover:bg-indigo-500 disabled:opacity-50">
          {busy ? "One moment…" : mode === "solo" ? "Plan a trip" : mode === "room" ? "Create a room" : "Join the room"}
        </button>
      </form>
      {mode === "room" && <p className="mt-2 text-xs text-slate-500">You&apos;ll get a code to share. Up to 12 people.</p>}
      {error && <p className="mt-2 text-sm text-rose-600">{error}</p>}
    </div>
  );
}

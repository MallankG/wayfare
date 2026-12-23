"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ArrowRight } from "lucide-react";

import { ApiError, createRoom, createTrip, joinRoom, setKey } from "@/lib/api";

import { ErrorNote, buttonClass, inputClass } from "./ui/kit";

type Mode = "solo" | "room" | "join";

/** Start planning alone, open a room for friends, or join one with its code. */
export default function StartTrip({ initialCode = "", joining = false }: { initialCode?: string; joining?: boolean }) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>(joining ? "join" : "solo");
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
    } finally {
      setBusy(false); // also on success: Next keeps this page alive, so coming back must not find a stuck button
    }
  }

  const needsName = mode !== "solo";
  const ready = mode === "solo" || (name.trim() && (mode === "room" || code.trim().length >= 6));

  return (
    <div>
      <div className="flex gap-1 rounded-full bg-wash p-1 text-sm" role="tablist" aria-label="How do you want to plan?">
        {([["solo", "Just me"], ["room", "With friends"], ["join", "Join"]] as [Mode, string][]).map(([m, label]) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
            className={`flex-1 whitespace-nowrap rounded-full px-2.5 py-2 transition-colors ${mode === m ? "bg-paper font-semibold text-ink ring-1 ring-line" : "text-gray-70 hover:text-ink"}`}>
            {label}
          </button>
        ))}
      </div>
      <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); if (ready) go(); }}>
        {mode === "join" && (
          <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="Room code, e.g. K7P-2QX"
            aria-label="Room code" maxLength={12} autoComplete="off" className={`${inputClass} font-mono tracking-widest`} />
        )}
        {needsName && (
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" aria-label="Your name"
            maxLength={40} className={inputClass} />
        )}
        <button type="submit" disabled={busy || !ready} className={`${buttonClass("primary", "lg")} w-full`}>
          {busy ? "One moment…" : mode === "solo" ? "Plan a trip" : mode === "room" ? "Create a room" : "Join the room"}
          {!busy && <ArrowRight aria-hidden className="size-4" />}
        </button>
      </form>
      <p className="mt-2.5 text-xs text-gray-70">
        {mode === "solo" ? "Chat with Wayfare; edit every stop once it's planned." : mode === "room" ? "You'll get a code and QR to share. Up to 12 people." : "Ask whoever invited you for the code."}
      </p>
      {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
    </div>
  );
}

"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { createTrip, setKey } from "@/lib/api";

export default function StartTrip() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const { trip_id, key } = await createTrip();
      setKey(trip_id, key);
      router.push(`/t/${trip_id}`);
    } catch {
      setError("Couldn't reach the Wayfare API. Is it running?");
      setBusy(false);
    }
  }

  return (
    <div>
      <button type="button" onClick={start} disabled={busy}
        className="rounded-xl bg-indigo-600 px-5 py-3 text-base font-medium text-white shadow-sm hover:bg-indigo-500 disabled:opacity-60">
        {busy ? "Starting…" : "Plan a trip"}
      </button>
      {error && <p className="mt-2 text-sm text-rose-600">{error}</p>}
    </div>
  );
}

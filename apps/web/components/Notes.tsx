"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError, putNotes } from "@/lib/api";

type Props = {
  tripId: string;
  notes: { text: string; version: number };
  readOnly?: boolean;
};

/** The shared trip doc. Saves shortly after you stop typing; if someone else saved first you get their text.
 *  shortcut: whole-text compare-and-swap, not a CRDT. Switch to Yjs if people edit the same doc at the same time a lot. */
export default function Notes({ tripId, notes, readOnly }: Props) {
  const [text, setText] = useState(notes.text);
  const [status, setStatus] = useState<string | null>(null);
  const version = useRef(notes.version);
  const dirty = useRef(false);

  // Someone else saved (live event → parent reload): take their text unless we have unsaved typing.
  useEffect(() => {
    if (notes.version !== version.current && !dirty.current) {
      version.current = notes.version;
      setText(notes.text);
    }
  }, [notes]);

  useEffect(() => {
    if (!dirty.current) return;
    const t = setTimeout(() => {
      setStatus("Saving…");
      putNotes(tripId, version.current, text).then(
        (saved) => {
          version.current = saved.version;
          dirty.current = false;
          setStatus("Saved");
        },
        (e: unknown) => {
          if (e instanceof ApiError && e.status === 409) {
            const latest = e.detail as { text: string; version: number };
            version.current = latest.version;
            dirty.current = false;
            setText(latest.text);
            setStatus("Someone else edited the notes at the same time; showing their version. Re-add your change.");
          } else setStatus("Couldn't save. Check your connection.");
        },
      );
    }, 800);
    return () => clearTimeout(t);
  }, [text, tripId]);

  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-2 flex items-baseline justify-between">
        <h3 className="text-lg font-semibold tracking-[-0.01em]">Trip notes</h3>
        <span className="text-xs text-gray-70/80">{status}</span>
      </div>
      <textarea
        value={text}
        readOnly={readOnly}
        onChange={(e) => {
          dirty.current = true;
          setText(e.target.value);
        }}
        rows={18}
        maxLength={20000}
        aria-label="Trip notes"
        placeholder="Packing list, who pays for what, flight numbers, ideas…"
        className="w-full rounded-2xl border border-line bg-paper p-5 font-serif text-[17px] leading-relaxed focus:border-ink focus:outline-none"
      />
    </div>
  );
}

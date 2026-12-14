"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { renderSVG } from "uqr";

import { Lock, LockOpen, RefreshCw } from "lucide-react";

import { ApiError, lockRoom, removeMember, rotateCode } from "@/lib/api";
import type { Member } from "@/lib/types";

import { ErrorNote, buttonClass } from "./ui/kit";

type Props = {
  tripId: string;
  code: string;
  locked: boolean;
  me: Member | null;
  members: Member[];
  online: Set<string>;
  onChanged: () => void;
};

/** The room badge in the header and its panel: invite link + QR for everyone; code rotation, lock and removing
 *  people for the organiser. */
export default function RoomMenu({ tripId, code, locked, me, members, online, onChanged }: Props) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const organiser = me?.role === "organiser";
  const invite = typeof window === "undefined" ? "" : `${window.location.origin}/join?code=${code}`;
  const qr = useMemo(() => (invite ? renderSVG(invite, { border: 1 }) : ""), [invite]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !panel.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  async function act(what: string, fn: () => Promise<unknown>) {
    setBusy(what);
    setError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? String(e.message) : "That didn't work. Try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="relative" ref={panel}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="dialog"
        className="flex h-8 items-center gap-1.5 whitespace-nowrap rounded-full border border-line bg-paper px-3 font-mono text-xs font-semibold tracking-wider text-ink transition-colors hover:border-ink">
        {locked && <Lock aria-label="Locked" className="size-3.5" />}<span className="max-sm:sr-only">Room</span>{code}
      </button>
      {open && (
        <div role="dialog" aria-label="Room" className="pop-in absolute left-0 top-full z-40 mt-2 w-80 origin-top-left rounded-3xl border border-line bg-paper p-5 shadow-2xl">
          <h2 className="text-sm font-semibold text-ink">Invite friends</h2>
          <p className="mt-0.5 text-xs text-gray-70">
            {locked ? "The room is locked: nobody new can join until it's unlocked." : "Anyone with the link or code can join with just a name."}
          </p>
          <div className="mt-3 flex items-center gap-3">
            <div className="h-24 w-24 shrink-0 overflow-hidden rounded-lg border border-line" aria-label="QR code for the invite link"
              dangerouslySetInnerHTML={{ __html: qr }} />
            <div className="min-w-0 space-y-2">
              <p className="font-mono text-lg font-semibold tracking-widest text-ink">{code}</p>
              <button type="button" onClick={() => navigator.clipboard.writeText(invite).then(() => setCopied(true), () => undefined)}
                className={buttonClass("primary", "sm")}>
                {copied ? "Link copied" : "Copy invite link"}
              </button>
            </div>
          </div>

          <h2 className="mt-4 text-sm font-semibold text-ink">People ({members.length})</h2>
          <ul className="mt-1.5 space-y-1">
            {members.map((m) => (
              <li key={m.id} className="flex items-center gap-2 text-sm">
                <span className={`size-2 rounded-full ${online.has(m.id) ? "bg-mark-olive" : "bg-gray-30"}`}
                  aria-label={online.has(m.id) ? "online" : "offline"} />
                <span className="truncate text-ink">{m.name}</span>
                {m.role === "organiser" && <span className="text-xs text-gray-70/80">organiser</span>}
                {m.id === me?.id && <span className="text-xs text-gray-70/80">(you)</span>}
                {organiser && m.id !== me?.id && (
                  <button type="button" disabled={busy !== null}
                    onClick={() => window.confirm(`Remove ${m.name} from this room? Their link will stop working.`)
                      && act(`remove-${m.id}`, () => removeMember(tripId, m.id))}
                    className="ml-auto text-xs text-mark-red hover:underline disabled:opacity-50">
                    {busy === `remove-${m.id}` ? "Removing…" : "Remove"}
                  </button>
                )}
              </li>
            ))}
          </ul>

          {organiser && (
            <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
              <button type="button" disabled={busy !== null} onClick={() => act("lock", () => lockRoom(tripId, !locked))}
                className={buttonClass("secondary", "sm")}>
                {locked ? <LockOpen aria-hidden className="size-3.5" /> : <Lock aria-hidden className="size-3.5" />}
                {locked ? "Unlock room" : "Lock room"}
              </button>
              <button type="button" disabled={busy !== null}
                onClick={() => window.confirm("Make a new code? The current link and code stop working.")
                  && act("rotate", () => rotateCode(tripId))}
                className={buttonClass("secondary", "sm")}>
                <RefreshCw aria-hidden className="size-3.5" />
                {busy === "rotate" ? "Making a new code…" : "New code"}
              </button>
            </div>
          )}
          {error && <div className="mt-3"><ErrorNote>{error}</ErrorNote></div>}
        </div>
      )}
    </div>
  );
}

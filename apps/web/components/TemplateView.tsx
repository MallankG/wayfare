"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ArrowLeft, Users } from "lucide-react";

import { ApiError, getTemplate, setKey, startFromTemplate } from "@/lib/api";
import { money } from "@/lib/format";
import type { TemplateDetail } from "@/lib/types";

import TopBar from "./TopBar";
import { Poster } from "./ui/brand";
import { EmptyState, ErrorNote, Field, ListSkeleton, Row, Rows, buttonClass, inputClass } from "./ui/kit";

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
    } finally {
      setBusy(null); // Next keeps this page mounted, so "busy" would still show on return
    }
  }

  if (missing) {
    return (
      <>
        <TopBar active="explore" />
        <main className="mx-auto w-full max-w-3xl flex-1 px-5 py-16">
          <EmptyState title="That trip isn't in the feed any more" body="It may have been replaced by a newer plan."
            action={<Link href="/explore" className={buttonClass("secondary")}>All ready-made trips</Link>} />
        </main>
      </>
    );
  }
  if (!t)
    return (
      <>
        <TopBar active="explore" />
        <main className="mx-auto w-full max-w-6xl flex-1 px-5 py-10"><ListSkeleton rows={4} /></main>
      </>
    );

  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10); // local date
  return (
    <div className="flex h-dvh flex-col max-md:pb-20">
      <TopBar active="explore" />
      <main className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <aside className="w-full shrink-0 space-y-6 overflow-y-auto border-b border-line bg-paper p-6 lg:w-[400px] lg:border-b-0 lg:border-r">
          <Link href="/explore" className="inline-flex items-center gap-1.5 text-sm text-gray-70 hover:text-ink">
            <ArrowLeft aria-hidden className="size-4" /> Ready-made trips
          </Link>
          <div className="msg-in">
            <Poster seed={t.slug} label={t.destinations[0] ?? t.title} className="aspect-[2/1] w-full overflow-hidden rounded-2xl" />
            <h1 className="mt-4 text-[1.75rem] font-semibold leading-[1.08] tracking-[-0.025em]">{t.title}</h1>
            <p className="mt-2 text-[15px] leading-relaxed text-gray-70">{t.summary}</p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {t.tags.map((tag) => (
                <span key={tag} className="rounded-full border border-line px-2.5 py-0.5 text-xs text-ink">{tag}</span>
              ))}
            </div>
          </div>
          <Rows>
            <Row label="Route">{t.destinations.join(" → ")}</Row>
            <Row label="Length"><span className="tabular">{t.days}</span> days</Row>
            <Row label="Style">{t.comfort} · {t.pace}</Row>
            <Row label="Per person"><span className="tabular font-semibold">{money(t.total_pp, t.currency)}</span>, travel and hotels included</Row>
          </Rows>

          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); use(false); }}>
            <h2 className="text-lg font-semibold tracking-[-0.01em]">Make it yours</h2>
            <Field label="Start date" hint="optional">
              <input type="date" value={start} min={today} onChange={(e) => setStart(e.target.value)} className={inputClass} />
            </Field>
            <Field label="Your name" hint="needed for a group room">
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={40} className={inputClass} />
            </Field>
            <div className="flex gap-2">
              <button type="submit" disabled={busy !== null} className={`${buttonClass("primary")} flex-1`}>
                {busy === "solo" ? "Starting…" : "Use this plan"}
              </button>
              <button type="button" onClick={() => use(true)} disabled={busy !== null} className={`${buttonClass("secondary")} flex-1`}>
                <Users aria-hidden className="size-4" />
                {busy === "room" ? "Starting…" : "With friends"}
              </button>
            </div>
            {error && <ErrorNote>{error}</ErrorNote>}
            <p className="text-sm text-gray-70">
              You get your own copy: every day, train and hotel moves to your dates. Drag stops, lock favourites, or tell
              Wayfare &ldquo;make it cheaper&rdquo;.
            </p>
          </form>
        </aside>
        <div className="min-h-[70vh] min-w-0 flex-1 lg:min-h-0">
          <Canvas tripId="" envelope={{ id: t.slug, version: 1, data: t.itinerary }} onChange={() => {}} readOnly preview />
        </div>
      </main>
    </div>
  );
}

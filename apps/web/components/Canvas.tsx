"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";

import { BedDouble, FileDown, Share2, Undo2 } from "lucide-react";

import { ApiError, downloadPdf, patchItinerary, restoreVersion, shareLink } from "@/lib/api";
import { city, dayLabel, money, timeOf } from "@/lib/format";
import type { Day, ItineraryEnvelope, PatchOp } from "@/lib/types";

import Notes from "./Notes";
import Scrapbook from "./Scrapbook";
import Timeline from "./Timeline";
import { ModeIcon } from "./ui/icons";
import { Chips, StatusPill, Tabs, buttonClass } from "./ui/kit";

const DayMap = dynamic(() => import("./DayMap"), { ssr: false, loading: () => <div className="h-full animate-pulse rounded-xl bg-wash" /> });

type Props = {
  tripId: string;
  envelope: ItineraryEnvelope;
  onChange: (e: ItineraryEnvelope) => void;
  readOnly?: boolean;
  preview?: boolean; // a feed template: no trip behind it, so no PDF, notes or scrapbook
  sig?: string | null;
  notes?: { text: string; version: number };
  photosKey?: number;
};

type Tab = "timeline" | "map" | "costs" | "notes" | "scrapbook";

export default function Canvas({ tripId, envelope, onChange, readOnly, preview, sig, notes, photosKey = 0 }: Props) {
  const it = envelope.data;
  const cur = it.brief.currency;
  const [dayIndex, setDayIndex] = useState(0);
  const [tab, setTab] = useState<Tab>("timeline");
  const [hover, setHover] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const day: Day | undefined = it.days[Math.min(dayIndex, it.days.length - 1)];
  const stay = it.stays.find((s) => s.city === day?.city && s.check_in <= day.date && day.date <= s.check_out);

  // Edits run one at a time and each sends the newest version, so quick successive edits never conflict with
  // themselves. `latest` tracks the server's newest envelope; the prop may briefly hold an optimistic copy.
  const latest = useRef(envelope);
  useEffect(() => {
    if (envelope.version !== latest.current.version) latest.current = envelope;
  }, [envelope]);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const [pending, setPending] = useState(0);
  const [exporting, setExporting] = useState(false);
  const busy = pending > 0;
  // Undo walks back through history: after restoring version t (creating version `after`), the next undo restores t-1.
  const [undoState, setUndoState] = useState<{ after: number; target: number } | null>(null);
  const undoFrom = undoState && undoState.after === envelope.version ? undoState.target : envelope.version;

  const commit = useCallback(
    (e: ItineraryEnvelope) => {
      latest.current = e;
      onChange(e);
    },
    [onChange],
  );

  const enqueue = useCallback(
    (task: (base: ItineraryEnvelope) => Promise<ItineraryEnvelope>, onDone?: (e: ItineraryEnvelope) => void) => {
      setPending((n) => n + 1);
      setNotice(null);
      queue.current = queue.current.then(async () => {
        const base = latest.current;
        try {
          const next = await task(base);
          commit(next);
          onDone?.(next);
        } catch (e) {
          if (e instanceof ApiError && e.status === 409) {
            const server = (e.detail as { itinerary?: ItineraryEnvelope }).itinerary;
            if (server) commit(server);
            setNotice("Someone else changed the plan. You're now looking at the latest version.");
          } else {
            onChange(base); // roll back an optimistic change
            setNotice(e instanceof Error ? e.message : "That edit didn't save.");
          }
        } finally {
          setPending((n) => n - 1);
        }
      });
    },
    [commit, onChange],
  );

  const apply = useCallback(
    (op: PatchOp, optimistic?: Day) => {
      if (optimistic) {
        const cur = latest.current;
        const days = [...cur.data.days];
        days[dayIndex] = optimistic;
        onChange({ ...cur, data: { ...cur.data, days } });
      }
      setUndoState(null);
      enqueue((base) => patchItinerary(tripId, base.version, op));
    },
    [tripId, dayIndex, onChange, enqueue],
  );

  function undo() {
    const target = undoFrom - 1;
    if (target < 1) return;
    enqueue(
      (base) => restoreVersion(tripId, base.version, target),
      (next) => setUndoState({ after: next.version, target }),
    );
  }

  async function share() {
    const { url } = await shareLink(tripId);
    await navigator.clipboard.writeText(url).catch(() => undefined);
    setNotice(`Read-only link copied: ${url}`);
  }

  async function pdf() {
    setExporting(true);
    setNotice("Preparing your PDF…");
    try {
      await downloadPdf(tripId, sig);
      setNotice(null);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "PDF export failed");
    } finally {
      setExporting(false);
    }
  }

  const budget = it.brief.budget_pp;
  const today = new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD, local
  const daysToGo = Math.round((Date.parse(it.brief.start) - Date.parse(today)) / 86400000);
  const errors = it.validation.issues.filter((i) => i.severity === "error");

  return (
    <section className="flex h-full min-h-0 flex-col bg-wash/60">
      <header className="border-b border-line bg-paper px-5 pt-3">
        <div className="flex flex-wrap items-end gap-x-6 gap-y-3 pt-2">
          <div className="min-w-0 flex-1">
            <p className="text-[13px] text-gray-70">
              {preview ? "Ready-made trip" : daysToGo > 0 ? `${daysToGo} day${daysToGo > 1 ? "s" : ""} to go` : "Your trip"}
            </p>
            <h2 className="truncate text-[clamp(1.75rem,3.2vw,2.75rem)] font-bold leading-[1.05] tracking-[-0.035em] text-ink" style={{ fontVariationSettings: '"wdth" 88' }}>{it.brief.destinations.map(city).join(" → ")}</h2>
            <p className="tabular text-[13px] text-gray-70">
              {dayLabel(it.brief.start)} – {dayLabel(it.brief.end)} · {it.brief.travellers} traveller
              {it.brief.travellers > 1 ? "s" : ""} · {it.brief.comfort} · {it.brief.pace}
            </p>
          </div>
          <div className="shrink-0 sm:text-right">
            <p className="tabular text-[clamp(1.75rem,3.2vw,2.75rem)] font-bold leading-none tracking-[-0.035em] text-brand" style={{ fontVariationSettings: '"wdth" 88' }}>
              {money(it.total_pp, cur)}
            </p>
            <p className="tabular mt-1 text-[13px] text-gray-70">per person{budget ? ` of ${money(budget, cur)}` : ""}</p>
            {budget ? (
              <div aria-hidden className="mt-1.5 h-1 w-32 overflow-hidden rounded-full bg-line sm:ml-auto">
                <div className={`h-1 rounded-full ${it.total_pp > budget ? "bg-mark-orange" : "bg-brand"}`} style={{ width: `${Math.min(100, (it.total_pp / budget) * 100)}%` }} />
              </div>
            ) : null}
          </div>
        </div>
        <div className="mt-2 flex flex-wrap-reverse items-center justify-between gap-x-4">
          <Tabs label="Canvas views" className="min-w-0 border-b-0" value={tab} onChange={setTab}
            tabs={(["timeline", "map", "costs", ...(preview ? [] : ["notes"]), ...(readOnly ? [] : ["scrapbook"])] as Tab[]).map((t) => ({
              id: t,
              label: t[0].toUpperCase() + t.slice(1),
            }))} />
          <div className="flex items-center gap-2 py-1.5 text-sm">
            {busy && <StatusPill label="Saving" tone="progress" />}
            {!readOnly && (
              <button type="button" onClick={undo} disabled={undoFrom <= 1} className={buttonClass("secondary", "sm")}>
                <Undo2 aria-hidden className="size-3.5" /> Undo
              </button>
            )}
            {!readOnly && (
              <button type="button" onClick={share} className={buttonClass("secondary", "sm")}>
                <Share2 aria-hidden className="size-3.5" /> Share
              </button>
            )}
            {!preview && (
              <button type="button" onClick={pdf} disabled={exporting} className={buttonClass("primary", "sm")}>
                <FileDown aria-hidden className="size-3.5" /> {exporting ? "Making PDF…" : "PDF"}
              </button>
            )}
          </div>
        </div>
        {notice && <p className="rise-in mb-3 mt-2 break-all rounded-xl bg-brand-tint px-3.5 py-2 text-[13px] text-brand-30">{notice}</p>}
        {errors.length > 0 && (
          <p className="rise-in mb-3 mt-2 flex items-start gap-2 rounded-xl border border-line px-3.5 py-2 text-[13px]">
            <span aria-hidden className="mt-1.5 size-2 shrink-0 rounded-full bg-mark-orange" />
            <span>
              <span className="font-semibold">{errors.length} thing{errors.length > 1 ? "s" : ""} to check:</span> {errors[0].message}
            </span>
          </p>
        )}
      </header>

      {(tab === "timeline" || tab === "map") && (
        <div className="border-b border-line bg-paper px-5 pb-2 pt-3">
          <Chips label="Days" value={dayIndex} onChange={setDayIndex}
            items={it.days.map((d, i) => ({ id: i, label: `Day ${i + 1} · ${dayLabel(d.date)} · ${city(d.city)}` }))} />
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto p-5">
        {tab === "scrapbook" ? (
          <Scrapbook tripId={tripId} refreshKey={photosKey}
            places={it.days.flatMap((d) => d.slots.flatMap((sl) => (sl.place ? [{ place_id: sl.place.place_id, name: sl.place.name }] : [])))} />
        ) : tab === "notes" ? (
          <Notes tripId={tripId} notes={notes ?? { text: "", version: 0 }} readOnly={readOnly} />
        ) : tab === "costs" ? (
          <Costs envelope={envelope} />
        ) : day ? (
          <div className={tab === "map" ? "grid h-full gap-4 lg:grid-cols-[minmax(0,1fr)_380px]" : ""}>
            {tab === "map" && (
              <div className="h-[60vh] lg:h-full">
                <DayMap day={day} stay={stay} highlight={hover} currency={cur}
                  onSelect={(id) => { setHover(id); document.getElementById(`slot-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }); }} />
              </div>
            )}
            <div className={tab === "map" ? "min-h-0 overflow-auto" : "mx-auto max-w-3xl"}>
              <div className="mb-3 flex items-baseline justify-between">
                <h3 className="text-xl font-semibold tracking-[-0.02em] text-ink">
                  {day.theme || `Day ${dayIndex + 1}`} <span className="font-normal text-gray-70">· {city(day.city)}</span>
                </h3>
                <span className="text-xs text-gray-70">
                  {day.weather ? `${day.weather.summary}${day.weather.t_max != null ? ` ${Math.round(day.weather.t_max)}°` : ""} · ` : ""}
                  {money(day.subtotal, cur)}
                </span>
              </div>
              {stay && <p className="mb-2 flex items-center gap-1.5 text-[13px] text-gray-70"><BedDouble aria-hidden className="size-4" /> {stay.name}</p>}
              <Timeline tripId={tripId} day={day} dayIndex={dayIndex} dayCount={it.days.length} currency={cur}
                readOnly={readOnly} highlight={hover} onHover={setHover} onOp={apply} />
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function Costs({ envelope }: { envelope: ItineraryEnvelope }) {
  const it = envelope.data;
  const cur = it.brief.currency;
  const total = Math.max(it.total_pp, 1);
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="msg-in rounded-3xl border border-line bg-paper p-6">
        <h3 className="text-lg font-semibold tracking-[-0.01em]">Per person</h3>
        <div className="mt-3 space-y-2">
          {Object.entries(it.cost_breakdown).map(([k, v]) => (
            <div key={k} className="flex items-center gap-3 text-sm">
              <span className="w-32 capitalize text-gray-70">{k.replace("_", " ")}</span>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-wash">
                <div className="h-2 rounded-full bg-brand transition-[width] duration-700 [transition-timing-function:var(--ease-out-quint)]" style={{ width: `${(v / total) * 100}%` }} />
              </div>
              <span className="tabular w-20 text-right">{money(v, cur)}</span>
            </div>
          ))}
        </div>
        <p className="tabular mt-4 text-right text-[17px] font-semibold">Total {money(it.total_pp, cur)}</p>
      </div>
      <div className="msg-in rounded-3xl border border-line bg-paper p-6">
        <h3 className="font-semibold">Getting there and between cities</h3>
        <ul className="mt-2 space-y-2 text-sm">
          {it.legs.map((l, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <ModeIcon mode={l.mode} className="size-4 text-brand" />
              <span className="font-medium">{city(l.from_name)} → {city(l.to_name)}</span>
              <span className="text-gray-70">{l.depart.slice(0, 10)} {timeOf(l.depart)}–{timeOf(l.arrive)}</span>
              <span>{money(l.cost, cur)}{l.cost_is_estimate ? " est." : ""}</span>
              {l.deep_link && <a href={l.deep_link} target="_blank" rel="noreferrer" className="text-brand hover:underline">Check prices</a>}
            </li>
          ))}
          {it.legs.length === 0 && <li className="text-gray-70">No long-distance travel.</li>}
        </ul>
      </div>
      <div className="msg-in rounded-3xl border border-line bg-paper p-6">
        <h3 className="font-semibold">Where you stay</h3>
        <ul className="mt-2 space-y-2 text-sm">
          {it.stays.map((s, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <BedDouble aria-hidden className="size-4 text-brand" />
              <span className="font-medium">{s.name}</span>
              <span className="text-gray-70">{s.check_in} → {s.check_out}</span>
              <span>{money(s.nightly, cur)}/night{s.cost_is_estimate ? " est." : ""}</span>
              {s.deep_link && <a href={s.deep_link} target="_blank" rel="noreferrer" className="text-brand hover:underline">Find rooms</a>}
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-gray-70/80">{it.attributions.join(" · ")}</p>
    </div>
  );
}

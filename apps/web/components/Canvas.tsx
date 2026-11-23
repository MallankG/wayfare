"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, downloadPdf, patchItinerary, restoreVersion, shareLink } from "@/lib/api";
import { city, dayLabel, money, timeOf, MODE_ICON } from "@/lib/format";
import type { Day, ItineraryEnvelope, PatchOp } from "@/lib/types";

import Notes from "./Notes";
import Scrapbook from "./Scrapbook";
import Timeline from "./Timeline";

const DayMap = dynamic(() => import("./DayMap"), { ssr: false, loading: () => <div className="h-full animate-pulse rounded-xl bg-slate-100" /> });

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

  const errors = it.validation.issues.filter((i) => i.severity === "error");

  return (
    <section className="flex h-full min-h-0 flex-col bg-slate-50">
      <header className="border-b border-slate-200 bg-white px-5 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0">
            <h2 className="truncate text-lg font-semibold text-slate-900">{it.brief.destinations.map(city).join(" → ")}</h2>
            <p className="text-xs text-slate-500">
              {dayLabel(it.brief.start)} – {dayLabel(it.brief.end)} · {it.brief.travellers} traveller
              {it.brief.travellers > 1 ? "s" : ""} · {it.brief.comfort} · {it.brief.pace} ·{" "}
              <span className="font-medium text-slate-700">{money(it.total_pp, cur)} per person</span>
              {it.brief.budget_pp ? ` of ${money(it.brief.budget_pp, cur)}` : ""}
            </p>
          </div>
          <div className="ml-auto flex items-center gap-2 text-sm">
            {busy && <span className="text-xs text-slate-400">Saving…</span>}
            {!readOnly && (
              <button type="button" onClick={undo} disabled={undoFrom <= 1}
                className="rounded-lg border border-slate-200 px-3 py-1.5 hover:bg-slate-50 disabled:opacity-40">
                Undo
              </button>
            )}
            {!readOnly && (
              <button type="button" onClick={share} className="rounded-lg border border-slate-200 px-3 py-1.5 hover:bg-slate-50">
                Share
              </button>
            )}
            {!preview && (
              <button type="button" onClick={pdf} disabled={exporting}
                className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-700 disabled:opacity-50">
                Export PDF
              </button>
            )}
          </div>
        </div>
        {notice && <p className="mt-2 break-all rounded-lg bg-indigo-50 px-3 py-1.5 text-xs text-indigo-800">{notice}</p>}
        {errors.length > 0 && (
          <p className="mt-2 rounded-lg bg-amber-50 px-3 py-1.5 text-xs text-amber-800">
            ⚠ {errors.length} thing{errors.length > 1 ? "s" : ""} to check: {errors[0].message}
          </p>
        )}
        <nav className="mt-3 flex gap-1" aria-label="Canvas views">
          {(["timeline", "map", "costs", ...(preview ? [] : ["notes"]), ...(readOnly ? [] : ["scrapbook"])] as Tab[]).map((t) => (
            <button key={t} type="button" onClick={() => setTab(t)} aria-current={tab === t}
              className={`rounded-lg px-3 py-1.5 text-sm capitalize ${tab === t ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
              {t}
            </button>
          ))}
        </nav>
      </header>

      {(tab === "timeline" || tab === "map") && (
        <div className="flex gap-2 overflow-x-auto border-b border-slate-200 bg-white px-5 py-2" role="tablist" aria-label="Days">
          {it.days.map((d, i) => (
            <button key={d.date} type="button" role="tab" aria-selected={i === dayIndex} onClick={() => setDayIndex(i)}
              className={`shrink-0 rounded-full px-3 py-1 text-xs ${i === dayIndex ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
              Day {i + 1} · {dayLabel(d.date)} · {city(d.city)}
            </button>
          ))}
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
                <h3 className="font-semibold text-slate-900">
                  {day.theme || `Day ${dayIndex + 1}`} <span className="font-normal text-slate-500">· {city(day.city)}</span>
                </h3>
                <span className="text-xs text-slate-500">
                  {day.weather ? `${day.weather.summary}${day.weather.t_max != null ? ` ${Math.round(day.weather.t_max)}°` : ""} · ` : ""}
                  {money(day.subtotal, cur)}
                </span>
              </div>
              {stay && <p className="mb-2 text-xs text-slate-500">🛏 {stay.name}</p>}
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
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <h3 className="font-semibold">Per person</h3>
        <div className="mt-3 space-y-2">
          {Object.entries(it.cost_breakdown).map(([k, v]) => (
            <div key={k} className="flex items-center gap-3 text-sm">
              <span className="w-32 capitalize text-slate-600">{k.replace("_", " ")}</span>
              <div className="h-2 flex-1 rounded bg-slate-100">
                <div className="h-2 rounded bg-indigo-500" style={{ width: `${(v / total) * 100}%` }} />
              </div>
              <span className="w-20 text-right tabular-nums">{money(v, cur)}</span>
            </div>
          ))}
        </div>
        <p className="mt-3 text-right text-sm font-semibold">Total {money(it.total_pp, cur)}</p>
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <h3 className="font-semibold">Getting there and between cities</h3>
        <ul className="mt-2 space-y-2 text-sm">
          {it.legs.map((l, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <span>{MODE_ICON[l.mode]}</span>
              <span className="font-medium">{city(l.from_name)} → {city(l.to_name)}</span>
              <span className="text-slate-500">{l.depart.slice(0, 10)} {timeOf(l.depart)}–{timeOf(l.arrive)}</span>
              <span>{money(l.cost, cur)}{l.cost_is_estimate ? " est." : ""}</span>
              {l.deep_link && <a href={l.deep_link} target="_blank" rel="noreferrer" className="text-indigo-600 hover:underline">Check prices</a>}
            </li>
          ))}
          {it.legs.length === 0 && <li className="text-slate-500">No long-distance travel.</li>}
        </ul>
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <h3 className="font-semibold">Where you stay</h3>
        <ul className="mt-2 space-y-2 text-sm">
          {it.stays.map((s, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <span>🛏</span>
              <span className="font-medium">{s.name}</span>
              <span className="text-slate-500">{s.check_in} → {s.check_out}</span>
              <span>{money(s.nightly, cur)}/night{s.cost_is_estimate ? " est." : ""}</span>
              {s.deep_link && <a href={s.deep_link} target="_blank" rel="noreferrer" className="text-indigo-600 hover:underline">Find rooms</a>}
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-slate-400">{it.attributions.join(" · ")}</p>
    </div>
  );
}

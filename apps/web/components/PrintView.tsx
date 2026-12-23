"use client";

import dynamic from "next/dynamic";
import { useParams, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { getTrip } from "@/lib/api";
import { city, dayLabel, hhmm, legMinutes, money, timeOf } from "@/lib/format";
import type { Itinerary } from "@/lib/types";
import { ModeIcon } from "./ui/icons";

const DayMap = dynamic(() => import("./DayMap"), { ssr: false });

declare global {
  interface Window {
    __wayfareReady?: boolean;
  }
}

/** The PDF template: the worker opens this page in headless Chromium and prints it once every map is drawn. */
export default function PrintView() {
  const { id } = useParams<{ id: string }>();
  const sig = useSearchParams().get("sig");
  const version = useSearchParams().get("v");
  const maps = useSearchParams().get("maps") !== "0"; // the server turns maps off on small (512 MB) hosts
  const [it, setIt] = useState<Itinerary | null>(null);
  const [failed, setFailed] = useState(false);
  const [drawn, setDrawn] = useState(0); // maps finish one at a time (see DayMap's freezeForPrint)

  useEffect(() => {
    getTrip(id, sig, version)
      .then((v) => (v.itinerary ? setIt(v.itinerary.data) : setFailed(true)))
      .catch(() => setFailed(true));
  }, [id, sig, version]);

  const mapDays = maps ? (it?.days.flatMap((d, i) => (d.slots.length > 0 ? [i] : [])) ?? []) : [];
  const onIdle = useCallback(() => setDrawn((n) => n + 1), []);
  useEffect(() => {
    if (it && drawn >= mapDays.length) window.__wayfareReady = true;
  }, [it, drawn, mapDays.length]);

  if (failed) return <p className="p-8">This itinerary isn&apos;t available.</p>;
  if (!it) return null;
  const cur = it.brief.currency;

  return (
    <main className="mx-auto max-w-4xl p-6 text-[13px] text-ink">
      <header className="border-b border-line pb-4">
        <p className="text-xs font-medium uppercase tracking-wide text-brand">Wayfare itinerary</p>
        <h1 className="mt-1 text-3xl font-semibold">{it.brief.destinations.map(city).join(" → ")}</h1>
        <p className="mt-1 text-gray-70">
          {dayLabel(it.brief.start)} – {dayLabel(it.brief.end)} · {it.brief.travellers} traveller(s) · {it.brief.comfort} ·{" "}
          {it.brief.pace} · <b>{money(it.total_pp, cur)} per person</b>
        </p>
        <div className="mt-3 grid grid-cols-2 gap-4">
          <div>
            <h2 className="font-semibold">Travel</h2>
            {it.legs.map((l, i) => (
              <p key={i}>
                <ModeIcon mode={l.mode} className="size-3.5" /> {city(l.from_name)} → {city(l.to_name)}, {l.depart.slice(0, 10)} {timeOf(l.depart)}–
                {timeOf(l.arrive)} · {money(l.cost, cur)}
                {l.cost_is_estimate ? " (est.)" : ""}
              </p>
            ))}
          </div>
          <div>
            <h2 className="font-semibold">Hotels</h2>
            {it.stays.map((s, i) => (
              <p key={i}>
                🛏 {s.name}, {s.check_in} → {s.check_out} · {money(s.nightly, cur)}/night
              </p>
            ))}
          </div>
        </div>
        {!maps && sig && (
          <p className="mt-3 text-xs text-gray-70">
            Day-by-day route maps: {`${location.origin}/share/${id}?sig=${sig}`}
          </p>
        )}
      </header>

      {it.days.map((d, i) => (
        <section key={d.date} className={i > 0 ? "print-break pt-6" : "pt-6"}>
          <h2 className="text-xl font-semibold">
            Day {i + 1} · {dayLabel(d.date)} · {city(d.city)}
            <span className="ml-2 text-sm font-normal text-gray-70">
              {d.theme} {d.weather ? `· ${d.weather.summary}` : ""} · {money(d.subtotal, cur)}
            </span>
          </h2>
          {maps && d.slots.length > 0 && (
            <div className="mt-3 h-72">
              {mapDays.indexOf(i) <= drawn && (
                <DayMap day={d} currency={cur} staticMap onIdle={onIdle}
                  stay={it.stays.find((s) => s.city === d.city && s.check_in <= d.date && d.date <= s.check_out)} />
              )}
            </div>
          )}
          <ol className="mt-3 space-y-2">
            {d.slots.map((s, n) => (
              <li key={s.id} className="break-inside-avoid">
                {s.leg_in && legMinutes(s.leg_in) > 1 && (
                  <p className="pl-16 text-xs text-gray-70">
                    <ModeIcon mode={s.leg_in.mode} className="size-3.5" /> {legMinutes(s.leg_in)} min{" "}
                    {s.leg_in.steps.filter((st) => st.mode !== "WALK").map((st) => st.line).filter(Boolean).join(", ")}
                    {s.leg_in.cost ? ` · ${money(s.leg_in.cost, cur)}` : ""}
                  </p>
                )}
                <div className="flex gap-3">
                  <span className="w-14 shrink-0 font-semibold tabular-nums">{hhmm(s.start)}</span>
                  <div>
                    <p className="font-semibold">
                      {n + 1}. {s.place?.name}{" "}
                      <span className="font-normal text-gray-70">
                        · until {hhmm(s.end)} · {money(s.cost, cur)}
                      </span>
                    </p>
                    {s.description && s.description !== s.place?.name && <p className="text-gray-70">{s.description}</p>}
                    {s.tips.map((t, k) => (
                      <p key={k} className="text-xs text-gray-70">💡 {t}</p>
                    ))}
                    {s.place?.opening_hours && <p className="text-xs text-gray-70">🕘 {s.place.opening_hours}</p>}
                    {s.booking && <p className="text-xs text-brand">{s.booking}</p>}
                    {s.notes && <p className="text-xs">📝 {s.notes}</p>}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </section>
      ))}

      <section className="print-break pt-6">
        <h2 className="text-xl font-semibold">Costs per person</h2>
        <table className="mt-2 w-full max-w-md">
          <tbody>
            {Object.entries(it.cost_breakdown).map(([k, v]) => (
              <tr key={k} className="border-b border-line">
                <td className="py-1 capitalize">{k.replace("_", " ")}</td>
                <td className="py-1 text-right tabular-nums">{money(v, cur)}</td>
              </tr>
            ))}
            <tr>
              <td className="py-1 font-semibold">Total</td>
              <td className="py-1 text-right font-semibold">{money(it.total_pp, cur)}</td>
            </tr>
          </tbody>
        </table>
        <p className="mt-6 text-[10px] text-gray-70/80">{it.attributions.join(" · ")}</p>
      </section>
    </main>
  );
}

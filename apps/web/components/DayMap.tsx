"use client";

import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";

import { MAP_STYLE } from "@/lib/api";
import { decodePolyline, legMinutes, MODE_COLOR, money } from "@/lib/format";
import type { Day, Leg, Stay } from "@/lib/types";

import { ModeIcon } from "./ui/icons";

// MapLibre 6 resolves its worker next to its own module URL, which Turbopack doesn't serve.
// `pnpm install` copies the worker into public/ (see package.json postinstall).
maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

type Props = {
  day: Day;
  currency: string;
  stay?: Stay;
  highlight?: string | null;
  onSelect?: (slotId: string) => void;
  staticMap?: boolean; // print view: no interaction, keep the canvas for the PDF
  onIdle?: () => void;
};

function legFeature(leg: Leg, id: string) {
  const coords = leg.polyline ? decodePolyline(leg.polyline) : [];
  if (coords.length < 2) return null;
  const transitColor = leg.steps.find((s) => s.color && s.mode !== "WALK")?.color;
  return {
    type: "Feature" as const,
    properties: { id, mode: leg.mode, color: leg.mode === "transit" && transitColor ? transitColor : MODE_COLOR[leg.mode] },
    geometry: { type: "LineString" as const, coordinates: coords },
  };
}

function markerElement(label: string, title: string, hotel: boolean, onClick?: () => void) {
  const el = document.createElement("button");
  el.type = "button";
  el.title = title;
  el.setAttribute("aria-label", title);
  el.className = hotel
    ? "grid size-8 place-items-center rounded-full bg-ink text-sm text-accent shadow-md ring-2 ring-paper"
    : "grid size-8 place-items-center rounded-full bg-brand text-xs font-semibold text-paper shadow-md ring-2 ring-paper transition-transform duration-300 [transition-timing-function:var(--ease-spring)]";
  el.textContent = label;
  if (onClick) el.addEventListener("click", onClick);
  return el;
}

/** Print: replace the live map with a picture of it (plus copies of its markers and credits) and destroy it, so a
 * long trip's maps never hold more than one WebGL context and tile cache in a small (512 MB) renderer. */
function freezeForPrint(m: maplibregl.Map): boolean {
  const box = m.getContainer();
  const shot = document.createElement("div");
  shot.style.cssText = "position:absolute;inset:0";
  let src: string;
  try {
    src = m.getCanvas().toDataURL("image/png");
  } catch {
    return false; // a tainted canvas can't be read: leave the live map in place rather than blocking the PDF
  }
  const img = document.createElement("img");
  img.src = src;
  img.alt = "";
  img.style.cssText = "width:100%;height:100%";
  shot.appendChild(img);
  box.querySelectorAll(".maplibregl-marker, .maplibregl-control-container").forEach((el) => shot.appendChild(el.cloneNode(true)));
  m.remove();
  box.appendChild(shot);
  return true;
}

export default function DayMap({ day, currency, stay, highlight, onSelect, staticMap, onIdle }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const markers = useRef<Map<string, HTMLElement>>(new Map());
  const [threeD, setThreeD] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!box.current) return;
    const m = new maplibregl.Map({
      container: box.current,
      style: MAP_STYLE,
      center: [day.slots[0]?.place?.lng ?? stay?.lng ?? 0, day.slots[0]?.place?.lat ?? stay?.lat ?? 0],
      zoom: 12,
      interactive: !staticMap,
      attributionControl: { compact: !staticMap },
      canvasContextAttributes: { preserveDrawingBuffer: !!staticMap, antialias: true },
    });
    if (!staticMap) m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    m.once("style.load", () => setReady(true)); // not "load": one stalled background tile would hide the route
    map.current = m;
    const observer = new ResizeObserver(() => map.current && m.resize()); // the pane can mount before layout settles
    observer.observe(box.current);
    return () => {
      observer.disconnect();
      if (map.current) m.remove(); // print maps remove themselves once frozen
      map.current = null;
      setReady(false);
    };
  }, [staticMap]); // eslint-disable-line react-hooks/exhaustive-deps

  // Route lines + numbered markers, redrawn whenever the day changes (edits, day switch).
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const legs = [
      ...day.slots.map((s) => (s.leg_in ? legFeature(s.leg_in, s.id) : null)),
      day.leg_home ? legFeature(day.leg_home, "home") : null,
    ].filter((f) => f !== null);
    const data = { type: "FeatureCollection" as const, features: legs };
    const src = m.getSource("legs") as maplibregl.GeoJSONSource | undefined;
    if (src) src.setData(data);
    else {
      m.addSource("legs", { type: "geojson", data });
      m.addLayer({
        id: "legs-casing",
        type: "line",
        source: "legs",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#ffffff", "line-width": 7, "line-opacity": 0.9 },
      });
      m.addLayer({
        id: "legs-solid",
        type: "line",
        source: "legs",
        filter: ["!", ["in", ["get", "mode"], ["literal", ["walk", "taxi"]]]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["get", "color"], "line-width": 4.5 },
      });
      m.addLayer({
        id: "legs-dashed",
        type: "line",
        source: "legs",
        filter: ["in", ["get", "mode"], ["literal", ["walk", "taxi"]]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-width": 4,
          "line-dasharray": ["match", ["get", "mode"], "walk", ["literal", [0.5, 1.6]], ["literal", [2, 1.5]]],
        },
      });
    }

    markers.current.forEach((el) => el.remove());
    markers.current.clear();
    const points = [
      ...(stay ? [{ id: "hotel", lng: stay.lng, lat: stay.lat, label: "🛏", title: stay.name, hotel: true }] : []),
      ...day.slots.flatMap((s, i) =>
        s.place ? [{ id: s.id, lng: s.place.lng, lat: s.place.lat, label: String(i + 1), title: s.place.name, hotel: false }] : [],
      ),
    ];
    const bounds = new maplibregl.LngLatBounds();
    for (const p of points) {
      const el = markerElement(p.label, p.title, p.hotel, p.hotel || !onSelect ? undefined : () => onSelect(p.id));
      new maplibregl.Marker({ element: el }).setLngLat([p.lng, p.lat]).addTo(m);
      markers.current.set(p.id, el);
      bounds.extend([p.lng, p.lat]);
    }
    for (const f of legs) for (const c of f.geometry.coordinates) bounds.extend(c);
    m.resize();
    if (!bounds.isEmpty()) m.fitBounds(bounds, { padding: { top: 72, bottom: 48, left: 48, right: 48 }, maxZoom: 15, duration: staticMap ? 0 : 600 });
    if (onIdle)
      m.once("idle", () => {
        if (staticMap) {
          if (freezeForPrint(m)) map.current = null; // removed: nothing else may touch it
        }
        onIdle();
      });
  }, [day, stay, ready, onSelect, onIdle, staticMap]);

  useEffect(() => {
    markers.current.forEach((el, id) => {
      el.classList.toggle("scale-125", id === highlight);
      el.classList.toggle("!bg-accent", id === highlight);
      el.classList.toggle("!text-ink", id === highlight);
    });
  }, [highlight, day]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    if (!threeD && m.getPitch() === 0) return; // a no-op easeTo would cancel the initial fitBounds animation
    m.easeTo({ pitch: threeD ? 60 : 0, bearing: threeD ? -20 : 0, duration: 800 });
  }, [threeD, ready]);

  const moving = [...day.slots.map((s) => s.leg_in), day.leg_home].filter((l): l is Leg => !!l);
  const walkKm = moving.filter((l) => l.mode === "walk").reduce((a, l) => a + (l.distance_m ?? 0), 0) / 1000;
  const transitCost = moving.filter((l) => l.mode !== "walk").reduce((a, l) => a + (l.cost ?? 0), 0);
  const movingMin = moving.reduce((a, l) => a + legMinutes(l), 0);

  return (
    <div className="relative h-full min-h-72 w-full overflow-hidden rounded-xl border border-line">
      <div ref={box} className="h-full w-full" />
      {!staticMap && (
        <button
          type="button"
          onClick={() => setThreeD((v) => !v)}
          className="absolute left-3 top-3 h-8 rounded-full border border-line bg-paper px-3.5 text-xs font-medium text-ink transition-colors hover:border-ink"
        >
          {threeD ? "2D" : "3D"}
        </button>
      )}
      <div className="absolute left-[4.5rem] right-14 top-3 flex w-fit flex-wrap gap-x-2 rounded-2xl border border-line bg-paper px-3.5 py-[7px] text-xs text-ink/80">
        <span>
          <ModeIcon mode="walk" className="mr-1 size-3.5 align-[-2px]" />{walkKm.toFixed(1)} km walking
        </span>
        <span>· {movingMin} min moving</span>
        <span>· {money(transitCost, currency)} on rides</span>
      </div>
    </div>
  );
}

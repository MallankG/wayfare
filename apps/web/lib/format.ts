import type { Leg, LegMode } from "./types";

/** Google polyline decoding (precision 6, as the API stores it). Returns [lng, lat] for GeoJSON. */
export function decodePolyline(encoded: string, precision = 6): [number, number][] {
  const coords: [number, number][] = [];
  const factor = 10 ** precision;
  let index = 0,
    lat = 0,
    lng = 0;
  while (index < encoded.length) {
    for (const which of [0, 1]) {
      let shift = 0,
        result = 0,
        b: number;
      do {
        b = encoded.charCodeAt(index++) - 63;
        result |= (b & 0x1f) << shift;
        shift += 5;
      } while (b >= 0x20);
      const delta = result & 1 ? ~(result >> 1) : result >> 1;
      if (which === 0) lat += delta;
      else lng += delta;
    }
    coords.push([lng / factor, lat / factor]);
  }
  return coords;
}

export const hhmm = (t: string) => t.slice(0, 5);
export const timeOf = (iso: string) => iso.slice(11, 16);
export const minutes = (a: string, b: string) =>
  Number(b.slice(0, 2)) * 60 + Number(b.slice(3, 5)) - (Number(a.slice(0, 2)) * 60 + Number(a.slice(3, 5)));
export const legMinutes = (l: Leg) => Math.round((Date.parse(l.arrive) - Date.parse(l.depart)) / 60000);
export const city = (c: string) => c.split(",")[0];

export function money(v: number | null | undefined, currency: string) {
  if (v == null) return "–";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(v);
  } catch {
    return `${Math.round(v)} ${currency}`;
  }
}

export function dayLabel(date: string) {
  return new Date(`${date}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

export const MODE_ICON: Record<LegMode, string> = {
  walk: "🚶",
  transit: "🚇",
  taxi: "🚕",
  train: "🚆",
  bus: "🚌",
  flight: "✈️",
  ferry: "⛴️",
};

export const MODE_COLOR: Record<LegMode, string> = {
  walk: "#64748b",
  transit: "#4f46e5",
  taxi: "#d97706",
  train: "#0f766e",
  bus: "#0369a1",
  flight: "#7c3aed",
  ferry: "#0891b2",
};

export function categoryIcon(category: string, kind: string) {
  if (kind === "meal") return "🍽️";
  const map: Record<string, string> = {
    museum: "🏛️",
    gallery: "🖼️",
    viewpoint: "🌄",
    park: "🌳",
    garden: "🌷",
    castle: "🏰",
    palace: "🏰",
    landmark: "⛪",
    market: "🧺",
    zoo: "🦒",
    aquarium: "🐠",
    cafe: "☕",
    bar: "🍸",
    pub: "🍺",
  };
  return map[category] ?? "📍";
}

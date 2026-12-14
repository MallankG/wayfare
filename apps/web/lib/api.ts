import type { ItineraryEnvelope, MyTrip, PatchOp, PlaceRef, Scrapbook, TemplateCard, TemplateDetail, TripView } from "./types";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
// OpenFreeMap: free OpenStreetMap vector tiles, no key. The Liberty style ships a `building-3d` extrusion layer.
export const MAP_STYLE = process.env.NEXT_PUBLIC_MAP_STYLE ?? "https://tiles.openfreemap.org/styles/liberty";

// The edit key is a bearer secret for one trip; it lives only in this browser.
const keyName = (tripId: string) => `wayfare:key:${tripId}`;
export const getKey = (tripId: string) =>
  typeof window === "undefined" ? null : window.localStorage.getItem(keyName(tripId));
export const setKey = (tripId: string, key: string) => window.localStorage.setItem(keyName(tripId), key);
export const forgetKey = (tripId: string) => window.localStorage.removeItem(keyName(tripId));

/** Every trip this browser holds a key for, as dashboard cards. Keys the server no longer accepts (removed from a
 *  room, or a trip that's gone) are forgotten. There are no accounts: the keys in this browser are the account. */
export async function myTrips(): Promise<MyTrip[]> {
  const prefix = keyName("");
  const trips = Object.keys(window.localStorage)
    .filter((k) => k.startsWith(prefix))
    .map((k) => ({ trip_id: k.slice(prefix.length), key: window.localStorage.getItem(k) ?? "" }))
    .slice(0, 50);
  if (!trips.length) return [];
  const res = await call<{ trips: MyTrip[]; unknown: string[] }>("/me/trips", { method: "POST", body: JSON.stringify({ trips }) });
  res.unknown.forEach(forgetKey);
  return res.trips;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(typeof detail === "string" ? detail : `request failed (${status})`);
  }
}

async function call<T>(path: string, init: RequestInit & { tripId?: string } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  const key = init.tripId ? getKey(init.tripId) : null;
  if (key) headers.set("X-Trip-Key", key);
  const res = await fetch(`${API}${path}`, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.detail ?? body);
  }
  return res.json() as Promise<T>;
}

type Joined = { trip_id: string; key: string; code?: string | null };
export const getFeed = (q?: string, tag?: string) => {
  const p = new URLSearchParams();
  if (q) p.set("q", q);
  if (tag) p.set("tag", tag);
  return call<{ templates: TemplateCard[]; tags: string[] }>(`/feed${p.size ? `?${p}` : ""}`);
};
export const getTemplate = (slug: string) => call<TemplateDetail>(`/feed/${encodeURIComponent(slug)}`);
/** Copy a ready-made trip into a new trip of your own (solo, or a room friends can join). */
export const startFromTemplate = (slug: string, body: { name: string; room: boolean; start?: string }) =>
  call<Joined>(`/feed/${encodeURIComponent(slug)}/use`, { method: "POST", body: JSON.stringify(body) });
export const createTrip = () => call<Joined>("/trips", { method: "POST" });
export const createRoom = (name: string) => call<Joined>("/rooms", { method: "POST", body: JSON.stringify({ name }) });
export const joinRoom = (code: string, name: string) =>
  call<Joined>("/rooms/join", { method: "POST", body: JSON.stringify({ code, name }) });
export const rotateCode = (tripId: string) => call<{ code: string }>(`/trips/${tripId}/code`, { method: "POST", tripId });
export const lockRoom = (tripId: string, locked: boolean) =>
  call<{ locked: boolean }>(`/trips/${tripId}/lock`, { method: "PUT", body: JSON.stringify({ locked }), tripId });
export const removeMember = (tripId: string, memberId: string) =>
  call<{ ok: boolean }>(`/trips/${tripId}/members/${memberId}`, { method: "DELETE", tripId });
export const vote = (tripId: string, id: string) =>
  call<unknown>(`/trips/${tripId}/variants/${id}/vote`, { method: "POST", tripId });
export const choose = (tripId: string, id: string) =>
  call<unknown>(`/trips/${tripId}/variants/${id}/choose`, { method: "POST", tripId });
export const putNotes = (tripId: string, baseVersion: number, text: string) =>
  call<{ text: string; version: number }>(`/trips/${tripId}/notes`, {
    method: "PUT",
    body: JSON.stringify({ base_version: baseVersion, text }),
    tripId,
  });

// With a share signature we never send the edit key: a share link is read-only even in the owner's browser.
export const getTrip = (tripId: string, sig?: string | null, version?: string | null) => {
  const q = new URLSearchParams();
  if (sig) q.set("sig", sig);
  if (version) q.set("v", version);
  return call<TripView>(`/trips/${tripId}${q.size ? `?${q}` : ""}`, sig ? {} : { tripId });
};

export const sendMessage = (tripId: string, text: string) =>
  call<{ run_id: string }>(`/trips/${tripId}/messages`, { method: "POST", body: JSON.stringify({ text }), tripId });

export const patchItinerary = (tripId: string, baseVersion: number, op: PatchOp) =>
  call<ItineraryEnvelope>(`/trips/${tripId}/itinerary`, {
    method: "PATCH",
    body: JSON.stringify({ base_version: baseVersion, op }),
    tripId,
  });

export const restoreVersion = (tripId: string, baseVersion: number, version: number) =>
  call<ItineraryEnvelope>(`/trips/${tripId}/itinerary/restore`, {
    method: "POST",
    body: JSON.stringify({ base_version: baseVersion, version }),
    tripId,
  });

export const searchPlaces = (tripId: string, q: string, day: number) =>
  call<PlaceRef[]>(`/trips/${tripId}/places?q=${encodeURIComponent(q)}&day=${day}`, { tripId });

export const shareLink = (tripId: string) => call<{ url: string; sig: string }>(`/trips/${tripId}/share`, { tripId });

export async function downloadPdf(tripId: string, sig?: string | null) {
  const key = sig ? null : getKey(tripId);
  const res = await fetch(`${API}/trips/${tripId}/pdf${sig ? `?sig=${encodeURIComponent(sig)}` : ""}`, {
    headers: key ? { "X-Trip-Key": key } : {},
  });
  if (!res.ok) throw new ApiError(res.status, "PDF export failed");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `wayfare-${tripId.slice(0, 8)}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

export const getScrapbook = (tripId: string) => call<Scrapbook>(`/trips/${tripId}/scrapbook`, { tripId });

export async function uploadPhotos(tripId: string, files: File[]) {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  const key = getKey(tripId);
  const res = await fetch(`${API}/trips/${tripId}/photos`, { method: "POST", body: form, headers: key ? { "X-Trip-Key": key } : {} });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.detail ?? "Upload failed");
  }
  return res.json() as Promise<{ photo_ids: string[] }>;
}

export const editPhoto = (tripId: string, id: string, patch: { caption?: string; place_id?: string; lat?: number; lng?: number }) =>
  call<unknown>(`/trips/${tripId}/photos/${id}`, { method: "PATCH", body: JSON.stringify(patch), tripId });

export const deletePhoto = (tripId: string, id: string) =>
  call<unknown>(`/trips/${tripId}/photos/${id}`, { method: "DELETE", tripId });

export async function downloadScrapbookPdf(tripId: string) {
  const key = getKey(tripId);
  const res = await fetch(`${API}/trips/${tripId}/scrapbook.pdf`, { headers: key ? { "X-Trip-Key": key } : {} });
  if (!res.ok) throw new ApiError(res.status, "Scrapbook PDF failed");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `wayfare-scrapbook-${tripId.slice(0, 8)}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}

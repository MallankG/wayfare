"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";

import { Landmark, MapPin } from "lucide-react";

import { ApiError, deletePhoto, downloadScrapbookPdf, editPhoto, getScrapbook, uploadPhotos } from "@/lib/api";
import type { PhotoCard, Scrapbook as Book, ScrapbookPlace } from "@/lib/types";

import type { ScrapbookMapHandle } from "./ScrapbookMap";

const ScrapbookMap = dynamic(() => import("./ScrapbookMap"), {
  ssr: false,
  loading: () => <div className="h-full animate-pulse rounded-xl bg-wash" />,
});

type Props = {
  tripId: string;
  places: { place_id: string; name: string }[]; // the trip's stops, for pinning unplaced photos
  refreshKey: number; // bumped by the room socket when anyone's photos change
};

export default function Scrapbook({ tripId, places, refreshKey }: Props) {
  const [book, setBook] = useState<Book | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [viewing, setViewing] = useState<PhotoCard | null>(null);
  const [pinning, setPinning] = useState<PhotoCard | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [replaying, setReplaying] = useState(false);
  const mapRef = useRef<ScrapbookMapHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(() => getScrapbook(tripId).then(setBook, () => setNotice("Couldn't load the scrapbook.")), [tripId]);
  useEffect(() => {
    load();
  }, [load, refreshKey]);
  const polls = useRef(0);
  useEffect(() => {
    if (!book?.pending.some((p) => p.status === "processing")) {
      polls.current = 0;
      return;
    }
    if (polls.current++ > 90) return; // ~3 minutes: the worker is down; the live socket will refresh us later
    const t = setTimeout(load, 2000); // photos are being processed on the worker
    return () => clearTimeout(t);
  }, [book, load]);
  useEffect(() => {
    const t = setInterval(load, 50 * 60 * 1000); // signed photo links are reused while they have an hour left: refresh before that
    return () => clearInterval(t);
  }, [load]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setNotice(`Uploading ${files.length} photo${files.length > 1 ? "s" : ""}…`);
    try {
      await uploadPhotos(tripId, Array.from(files).slice(0, 20));
      setNotice("Uploaded. Placing them on the map…");
      load();
    } catch (e) {
      setNotice(e instanceof ApiError ? String(e.message) : "Upload failed.");
    }
  }

  async function pinAt(lat: number, lng: number) {
    if (!pinning) return;
    await editPhoto(tripId, pinning.id, { lat, lng });
    setPinning(null);
    load();
  }

  async function replay() {
    if (!book || replaying) return;
    setReplaying(true);
    const ordered = [...book.places].sort((a, b) => (a.photos[0]?.taken_at ?? "").localeCompare(b.photos[0]?.taken_at ?? ""));
    for (const p of ordered) {
      setSelected(p.key);
      await mapRef.current?.flyTo(p);
      await new Promise((r) => setTimeout(r, 1800));
    }
    setReplaying(false);
  }

  const place: ScrapbookPlace | undefined = book?.places.find((p) => p.key === selected);
  const onSelect = useCallback((key: string) => setSelected(key), []);

  return (
    <div className="grid h-full gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="relative h-[60vh] overflow-hidden rounded-xl border border-line lg:h-full">
        <ScrapbookMap places={book?.places ?? []} selected={selected} onSelect={onSelect} pinMode={!!pinning} onPin={pinAt}
          handle={mapRef} />
        <div className="absolute left-3 right-14 top-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => fileInput.current?.click()}
            className="inline-flex h-9 items-center rounded-full bg-brand px-4 text-sm font-medium text-paper transition-colors hover:bg-brand-20">
            + Add photos
          </button>
          <button type="button" onClick={replay} disabled={!book?.places.length || replaying}
            className="inline-flex h-9 items-center rounded-full border border-line bg-paper px-4 text-sm font-medium transition-colors hover:border-ink disabled:text-gray-70">
            {replaying ? "Replaying…" : "▶ Replay trip"}
          </button>
          <button type="button" disabled={!book?.places.length} onClick={async () => {
            setNotice("Preparing the scrapbook PDF…");
            try {
              await downloadScrapbookPdf(tripId);
              setNotice(null);
            } catch {
              setNotice("Couldn't make the PDF right now.");
            }
          }}
            className="inline-flex h-9 items-center rounded-full border border-line bg-paper px-4 text-sm font-medium transition-colors hover:border-ink disabled:text-gray-70">
            PDF
          </button>
        </div>
        <input ref={fileInput} type="file" multiple accept="image/jpeg,image/png,image/webp,image/heic,image/heif" hidden
          onChange={(e) => upload(e.target.files)} />
        {pinning && (
          <p className="rise-in absolute inset-x-3 bottom-3 rounded-2xl bg-ink px-4 py-2.5 text-sm text-paper shadow-lg">
            Click the map where this photo was taken.{" "}
            <button type="button" className="underline" onClick={() => setPinning(null)}>Cancel</button>
          </p>
        )}
        {place && (
          <section className="absolute bottom-3 left-3 max-h-[45%] w-[min(420px,calc(100%-1.5rem))] overflow-auto rounded-xl bg-paper p-3 shadow-xl ring-1 ring-line"
            aria-label={`Photos at ${place.name}`}>
            <div className="flex items-baseline justify-between gap-2">
              <h3 className="font-semibold text-ink">{place.name}</h3>
              <button type="button" onClick={() => setSelected(null)} aria-label="Close" className="text-gray-70/80 hover:text-gray-70">✕</button>
            </div>
            {place.model && <p className="text-[11px] text-gray-70/80">{place.model.attribution}</p>}
            <div className="mt-2 grid grid-cols-3 gap-2">
              {place.photos.map((p) => (
                <button key={p.id} type="button" onClick={() => setViewing(p)} className="aspect-square overflow-hidden rounded-lg">
                  {/* eslint-disable-next-line @next/next/no-img-element -- signed storage URLs, not optimisable */}
                  <img src={p.thumb ?? ""} alt={p.caption || `Photo by ${p.by}`} className="h-full w-full object-cover" />
                </button>
              ))}
            </div>
          </section>
        )}
      </div>

      <aside className="min-h-0 space-y-4 overflow-auto">
        {notice && <p className="rounded-lg bg-brand-tint px-3 py-2 text-xs text-brand-30">{notice}</p>}
        <div>
          <h3 className="text-sm font-semibold text-ink">Places ({book?.places.length ?? 0})</h3>
          <ul className="mt-1 space-y-1 text-sm">
            {book?.places.map((p) => (
              <li key={p.key}>
                <button type="button" onClick={() => { setSelected(p.key); mapRef.current?.flyTo(p); }}
                  className={`w-full rounded-lg px-2 py-1 text-left hover:bg-wash ${selected === p.key ? "bg-brand-tint" : ""}`}>
                  {p.model ? <Landmark aria-hidden className="mr-1.5 inline size-3.5 text-brand" /> : <MapPin aria-hidden className="mr-1.5 inline size-3.5 text-brand" />}{p.name} <span className="text-gray-70/80">· {p.photos.length}</span>
                </button>
              </li>
            ))}
            {book && !book.places.length && <li className="text-xs text-gray-70">Photos with location appear here and on the map.</li>}
          </ul>
        </div>
        {(book?.unplaced.length ?? 0) > 0 && (
          <div>
            <h3 className="text-sm font-semibold text-ink">Needs a place ({book?.unplaced.length})</h3>
            <p className="text-xs text-gray-70">These had no location data. Pin them to a stop or on the map.</p>
            <ul className="mt-2 space-y-2">
              {book?.unplaced.map((p) => (
                <li key={p.id} className="flex items-center gap-2">
                  {/* eslint-disable-next-line @next/next/no-img-element -- signed storage URLs */}
                  <img src={p.thumb ?? ""} alt="" className="h-12 w-12 rounded-lg object-cover" />
                  <div className="flex flex-1 flex-col gap-1">
                    <select aria-label="Pin to a stop" defaultValue="" className="rounded border border-line bg-paper px-1 py-0.5 text-xs"
                      onChange={(e) => e.target.value && editPhoto(tripId, p.id, { place_id: e.target.value }).then(load)}>
                      <option value="" disabled>Pin to a stop…</option>
                      {places.map((pl) => <option key={pl.place_id} value={pl.place_id}>{pl.name}</option>)}
                    </select>
                    <button type="button" onClick={() => setPinning(p)} className="text-left text-xs text-brand hover:underline">
                      or click on the map
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
        {(book?.pending.length ?? 0) > 0 && (
          <p className="text-xs text-gray-70">
            {book?.pending.filter((p) => p.status === "processing").length} processing
            {book?.pending.some((p) => p.status === "failed") && " · some files weren't valid photos"}
          </p>
        )}
        <p className="text-[11px] text-gray-70/80">
          Photos are private to this trip. Location data is removed from the copies shown here.
        </p>
      </aside>

      {viewing && (
        <div role="dialog" aria-modal="true" aria-label="Photo" className="fixed inset-0 z-50 grid place-items-center bg-black/80 p-6"
          onClick={() => setViewing(null)}>
          <figure className="max-h-full max-w-5xl" onClick={(e) => e.stopPropagation()}>
            {/* eslint-disable-next-line @next/next/no-img-element -- signed storage URLs */}
            <img src={viewing.url ?? ""} alt={viewing.caption || `Photo by ${viewing.by}`} className="max-h-[80vh] rounded-lg" />
            <figcaption className="mt-3 flex items-center gap-3 text-sm text-paper">
              <span>{viewing.caption || "No caption"} · by {viewing.by}{viewing.taken_at ? ` · ${viewing.taken_at.slice(0, 16).replace("T", " ")}` : ""}</span>
              {viewing.mine && (
                <>
                  <button type="button" className="underline" onClick={async () => {
                    const caption = window.prompt("Caption", viewing.caption) ?? viewing.caption;
                    await editPhoto(tripId, viewing.id, { caption });
                    setViewing(null);
                    load();
                  }}>Edit caption</button>
                  <button type="button" className="text-mark-peach underline" onClick={async () => {
                    if (!window.confirm("Delete this photo for everyone? This can't be undone.")) return;
                    await deletePhoto(tripId, viewing.id);
                    setViewing(null);
                    load();
                  }}>Delete</button>
                </>
              )}
              <button type="button" className="ml-auto underline" onClick={() => setViewing(null)}>Close</button>
            </figcaption>
          </figure>
        </div>
      )}
    </div>
  );
}

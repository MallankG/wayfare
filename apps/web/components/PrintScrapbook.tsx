"use client";

import { useParams, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { API } from "@/lib/api";
import type { Scrapbook } from "@/lib/types";

/** Photo-book layout for the scrapbook PDF: one section per place, photos with captions. Printed by the worker. */
export default function PrintScrapbook() {
  const { id } = useParams<{ id: string }>();
  const psig = useSearchParams().get("psig") ?? "";
  const [book, setBook] = useState<Scrapbook | null>(null);

  useEffect(() => {
    fetch(`${API}/trips/${id}/scrapbook?psig=${encodeURIComponent(psig)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setBook, () => setBook(null));
  }, [id, psig]);

  useEffect(() => {
    if (!book) return;
    const imgs = Array.from(document.images);
    Promise.all(imgs.map((img) => (img.complete ? Promise.resolve() : new Promise((r) => { img.onload = img.onerror = r; })))).then(
      () => (window.__wayfareReady = true),
    );
  }, [book]);

  if (!book) return null;
  const sections = [...book.places].sort((a, b) => (a.photos[0]?.taken_at ?? "").localeCompare(b.photos[0]?.taken_at ?? ""));
  return (
    <main className="mx-auto max-w-4xl p-6 text-slate-800">
      <p className="text-xs font-medium uppercase tracking-wide text-indigo-600">Wayfare scrapbook</p>
      <h1 className="mt-1 text-3xl font-semibold">Our trip in photos</h1>
      {sections.map((p, i) => (
        <section key={p.key} className={i > 0 ? "print-break pt-6" : "pt-6"}>
          <h2 className="text-xl font-semibold">{p.name}</h2>
          <div className="mt-3 grid grid-cols-2 gap-3">
            {p.photos.map((ph) => (
              <figure key={ph.id} className="break-inside-avoid">
                {/* eslint-disable-next-line @next/next/no-img-element -- signed storage URLs */}
                <img src={ph.url ?? ""} alt={ph.caption} className="w-full rounded-lg" />
                <figcaption className="mt-1 text-xs text-slate-500">
                  {ph.caption ? `${ph.caption} · ` : ""}by {ph.by}{ph.taken_at ? ` · ${ph.taken_at.slice(0, 10)}` : ""}
                </figcaption>
              </figure>
            ))}
          </div>
          {p.model && <p className="mt-2 text-[10px] text-slate-400">{p.model.attribution}</p>}
        </section>
      ))}
      <p className="mt-8 text-[10px] text-slate-400">Map data © OpenStreetMap contributors · Wayfare</p>
    </main>
  );
}

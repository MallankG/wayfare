"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { getFeed } from "@/lib/api";
import { money } from "@/lib/format";
import type { TemplateCard } from "@/lib/types";

const GRADIENTS = [
  "from-indigo-500 to-sky-400",
  "from-rose-500 to-amber-400",
  "from-emerald-500 to-teal-400",
  "from-violet-500 to-fuchsia-400",
  "from-orange-500 to-yellow-400",
  "from-cyan-600 to-blue-400",
];

function gradient(slug: string) {
  let h = 0;
  for (const ch of slug) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return GRADIENTS[h % GRADIENTS.length];
}

export function TripCard({ t }: { t: TemplateCard }) {
  return (
    <Link href={`/explore/${t.slug}`}
      className="group flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
      <div className={`relative h-32 bg-gradient-to-br ${gradient(t.slug)}`}>
        {t.cover_url && (
          // eslint-disable-next-line @next/next/no-img-element -- openly licensed images on Wikimedia, not optimisable here
          <img src={t.cover_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        )}
        <span className="absolute bottom-2 left-3 rounded-full bg-black/40 px-2 py-0.5 text-xs font-medium text-white backdrop-blur">
          {t.days} days · {t.destinations.join(" → ")}
        </span>
      </div>
      <div className="flex flex-1 flex-col p-4">
        <h3 className="font-semibold text-slate-900 group-hover:text-indigo-700">{t.title}</h3>
        <p className="mt-1 line-clamp-2 text-sm text-slate-600">{t.summary}</p>
        <div className="mt-auto flex items-center justify-between pt-3 text-xs text-slate-500">
          <span>
            <span className="font-medium text-slate-800">{money(t.total_pp, t.currency)}</span> pp · {t.comfort} · {t.pace}
          </span>
          {t.uses > 0 && <span>{t.uses} planned</span>}
        </div>
      </div>
    </Link>
  );
}

/** Ready-made trips to start from. `limit` shows a short row (home page); without it, search and tag filters. */
export default function Feed({ limit }: { limit?: number }) {
  const [cards, setCards] = useState<TemplateCard[] | null>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [q, setQ] = useState("");
  const [tag, setTag] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const t = setTimeout(
      () =>
        getFeed(q.trim() || undefined, tag ?? undefined).then(
          (r) => {
            setCards(r.templates);
            setTags(r.tags);
            setFailed(false);
          },
          () => setFailed(true),
        ),
      q ? 250 : 0, // debounce typing
    );
    return () => clearTimeout(t);
  }, [q, tag]);

  const shown = limit ? cards?.slice(0, limit) : cards;
  return (
    <div>
      {!limit && (
        <div className="mb-5 space-y-3">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search: city, food, beach, history…"
            aria-label="Search ready-made trips"
            className="w-full rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:border-indigo-300 focus:outline-none" />
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by tag">
            {tags.map((t) => (
              <button key={t} type="button" aria-pressed={tag === t} onClick={() => setTag(tag === t ? null : t)}
                className={`rounded-full px-3 py-1 text-xs ${tag === t ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
                {t}
              </button>
            ))}
          </div>
        </div>
      )}
      {failed && <p className="text-sm text-slate-500">Couldn&apos;t load ready-made trips right now.</p>}
      {!cards && !failed && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => <div key={i} className="h-60 animate-pulse rounded-2xl bg-slate-100" />)}
        </div>
      )}
      {shown && shown.length === 0 && <p className="text-sm text-slate-500">No ready-made trips match that yet.</p>}
      {shown && shown.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((t) => <TripCard key={t.slug} t={t} />)}
        </div>
      )}
    </div>
  );
}

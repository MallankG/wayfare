"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Search } from "lucide-react";

import { getFeed } from "@/lib/api";
import { money } from "@/lib/format";
import type { TemplateCard } from "@/lib/types";

import { Poster } from "./ui/brand";
import { Chips, EmptyState } from "./ui/kit";

export function TripCard({ t, index = 0 }: { t: TemplateCard; index?: number }) {
  return (
    <Link href={`/explore/${t.slug}`} style={{ animationDelay: `${Math.min(index, 8) * 60}ms` }}
      className="msg-in lift group flex flex-col overflow-hidden rounded-3xl border border-line bg-paper hover:border-gray-70">
      <div className="relative aspect-[2/1] overflow-hidden bg-wash">
        {t.cover_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- openly licensed images on Wikimedia, not optimisable here
          <img src={t.cover_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        ) : (
          <Poster seed={t.slug} label={t.destinations[0] ?? t.title} className="h-full w-full" />
        )}
        <span className="absolute left-3 top-3 rounded-full bg-paper px-2.5 py-0.5 text-xs font-medium text-ink">
          <span className="tabular">{t.days}</span> days
        </span>
      </div>
      <div className="flex flex-1 flex-col p-4">
        <h3 className="text-[17px] font-semibold tracking-[-0.01em]">{t.title}</h3>
        <p className="mt-1 line-clamp-2 text-sm leading-relaxed text-gray-70">{t.summary}</p>
        <div className="mt-auto flex items-center justify-between pt-4 text-[13px] text-gray-70">
          <span>
            <span className="tabular font-semibold text-ink">{money(t.total_pp, t.currency)}</span> per person · {t.comfort}
          </span>
          {t.uses > 0 && <span className="tabular">{t.uses} planned</span>}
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
        <div className="mb-6 space-y-3">
          <label className="composer flex items-center gap-2.5 rounded-full bg-wash px-4">
            <Search aria-hidden className="size-4 text-gray-70" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search: a city, food, beaches, history…"
              aria-label="Search ready-made trips" className="h-11 flex-1 bg-transparent text-[15px] placeholder:text-gray-70 focus:outline-none" />
          </label>
          {tags.length > 0 && (
            <Chips label="Filter by tag" items={[{ id: "", label: "All" }, ...tags.map((t) => ({ id: t, label: t }))]}
              value={tag ?? ""} onChange={(id) => setTag(id || null)} />
          )}
        </div>
      )}
      {failed && <p className="text-sm text-gray-70">Couldn&apos;t load ready-made trips right now.</p>}
      {!cards && !failed && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => <div key={i} className="skeleton h-64 rounded-3xl" />)}
        </div>
      )}
      {shown && shown.length === 0 && (
        <EmptyState title="Nothing matches that yet" body="Try another city or tag, or plan your own trip from scratch." />
      )}
      {shown && shown.length > 0 && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((t, i) => <TripCard key={t.slug} t={t} index={i} />)}
        </div>
      )}
    </div>
  );
}

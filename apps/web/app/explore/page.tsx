import Link from "next/link";

import Feed from "@/components/Feed";

export const metadata = { title: "Explore ready-made trips · Wayfare" };

export default function ExplorePage() {
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">
      <Link href="/" className="text-sm font-medium text-indigo-600">← Wayfare</Link>
      <h1 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">Ready-made trips</h1>
      <p className="mt-2 max-w-2xl text-slate-600">
        Hour-by-hour plans for popular trips, with real opening hours, routes and costs. Use one as it is, or make it
        yours: move the dates, drag stops around, or ask Wayfare to change it.
      </p>
      <div className="mt-8">
        <Feed />
      </div>
    </main>
  );
}

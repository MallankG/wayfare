import Link from "next/link";

import Feed from "@/components/Feed";
import MyTrips from "@/components/MyTrips";
import StartTrip from "@/components/StartTrip";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-6 py-16">
      <p className="text-sm font-medium text-indigo-600">Wayfare</p>
      <h1 className="mt-2 text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
        Plan the trip in one chat. Edit it together.
      </h1>
      <p className="mt-4 max-w-xl text-lg text-slate-600">
        Tell Wayfare where you want to go. A team of agents checks trains, flights, hotels, opening hours and walking
        times, then lays out every day hour by hour, on a map, within your budget.
      </p>
      <div className="mt-8">
        <StartTrip />
      </div>
      <ul className="mt-12 grid gap-4 text-sm text-slate-600 sm:grid-cols-3">
        <li><span className="font-medium text-slate-900">Hour by hour.</span> Times are computed from real routes and opening hours.</li>
        <li><span className="font-medium text-slate-900">Editable canvas.</span> Drag, lock, add stops; everything re-times instantly.</li>
        <li><span className="font-medium text-slate-900">Day maps.</span> Walk, metro or taxi per leg, picked for your budget.</li>
      </ul>
      <MyTrips />
      <section className="mt-16" aria-labelledby="popular">
        <div className="flex items-baseline justify-between">
          <h2 id="popular" className="text-xl font-semibold text-slate-900">Or start from a ready-made trip</h2>
          <Link href="/explore" className="text-sm font-medium text-indigo-600 hover:underline">See all →</Link>
        </div>
        <p className="mt-1 text-sm text-slate-600">Popular plans you can use as they are or change any way you like.</p>
        <div className="mt-5">
          <Feed limit={3} />
        </div>
      </section>
    </main>
  );
}

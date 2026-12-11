import Link from "next/link";
import { CalendarClock, Map as MapIcon, MessagesSquare, PencilRuler, Vote, Images } from "lucide-react";

import Feed from "@/components/Feed";
import Hero from "@/components/Hero";
import MyTrips from "@/components/MyTrips";

const STEPS = [
  { icon: MessagesSquare, title: "Say it like you would to a friend", body: "Budgets, dates, must-sees, the one vegetarian. In the web app, or by adding Wayfare to Telegram, Discord or iMessage." },
  { icon: CalendarClock, title: "Agents plan it hour by hour", body: "Transport, hotels and every stop, timed against real routes and opening hours, within the budget." },
  { icon: Vote, title: "The group picks", body: "Two or three real options, each respecting everyone's limits. Vote in the chat; the majority wins." },
  { icon: PencilRuler, title: "Edit it together", body: "Drag, lock and add stops on a shared canvas. Every change re-times the day instantly." },
  { icon: MapIcon, title: "See every day on a map", body: "Walk, metro or taxi per leg, picked for your budget, on 3D OpenStreetMap." },
  { icon: Images, title: "Keep the trip", body: "Photos pin themselves to where they were taken, on a 3D scrapbook. Export it all to PDF." },
];

export default function Home() {
  return (
    <>
      <Hero />
      <main className="mx-auto w-full max-w-6xl flex-1 px-5 pb-24">
        <MyTrips />
        <section className="mt-16" aria-labelledby="how">
          <h2 id="how" className="text-[clamp(1.5rem,2.6vw,2rem)] font-semibold tracking-[-0.025em]">From one message to a whole trip</h2>
          <ul className="mt-6 grid gap-x-8 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
            {STEPS.map(({ icon: Icon, title, body }, i) => (
              <li key={title} className="msg-in" style={{ animationDelay: `${i * 60}ms` }}>
                <span className="grid size-10 place-items-center rounded-full bg-harbor-tint text-harbor">
                  <Icon aria-hidden className="size-5" />
                </span>
                <p className="mt-3 font-semibold">{title}</p>
                <p className="mt-1 text-[15px] leading-relaxed text-gray-70">{body}</p>
              </li>
            ))}
          </ul>
        </section>
        <section className="mt-20" aria-labelledby="popular">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 id="popular" className="text-[clamp(1.5rem,2.6vw,2rem)] font-semibold tracking-[-0.025em]">Or start from a ready-made trip</h2>
              <p className="mt-1 text-[15px] text-gray-70">Popular plans you can use as they are, or change any way you like.</p>
            </div>
            <Link href="/explore" className="text-[15px] font-medium text-harbor hover:underline">See all →</Link>
          </div>
          <div className="mt-6">
            <Feed limit={3} />
          </div>
        </section>
      </main>
    </>
  );
}

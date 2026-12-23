import Feed from "@/components/Feed";
import TopBar from "@/components/TopBar";
import { PageHeader } from "@/components/ui/kit";

export const metadata = { title: "Ready-made trips" };

export default function ExplorePage() {
  return (
    <>
      <TopBar active="explore" />
      <main className="mx-auto w-full max-w-6xl flex-1 px-5 pb-28 pt-10 md:pb-16 md:pt-14">
        <PageHeader
          title="Ready-made trips"
          lead="Hour-by-hour plans for popular trips, with real opening hours, routes and costs. Use one as it is, or make it yours: move the dates, drag stops around, or ask Wayfare to change it."
        />
        <div className="mt-8">
          <Feed />
        </div>
      </main>
    </>
  );
}

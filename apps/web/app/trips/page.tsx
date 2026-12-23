import MyTrips from "@/components/MyTrips";
import TopBar from "@/components/TopBar";
import { PageHeader } from "@/components/ui/kit";

export const metadata = { title: "Your trips" };

export default function TripsPage() {
  return (
    <>
      <TopBar active="trips" />
      <main className="mx-auto w-full max-w-6xl flex-1 px-5 pb-28 pt-10 md:pb-16 md:pt-14">
        <PageHeader title="Your trips" lead="Trips you've started or joined in this browser. Pick up where you left off." />
        <div className="mt-8">
          <MyTrips />
        </div>
      </main>
    </>
  );
}

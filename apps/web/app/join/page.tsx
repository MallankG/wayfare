import { Suspense } from "react";

import JoinFromLink from "@/components/JoinFromLink";
import TopBar from "@/components/TopBar";

export const metadata = { title: "Join a trip" };

export default function JoinPage() {
  return (
    <>
      <TopBar />
      <main className="mx-auto grid w-full max-w-md flex-1 content-center px-5 py-16">
        <h1 className="text-[clamp(1.75rem,3.4vw,2.5rem)] font-semibold leading-[1.05] tracking-[-0.025em]">Join your friends&apos; trip</h1>
        <p className="mt-2 text-[15px] text-gray-70">Add your name and you&apos;re in: chat, vote on plans and edit the itinerary together.</p>
        <div className="msg-in mt-8 rounded-3xl border border-line p-5">
          <Suspense fallback={null}>
            <JoinFromLink />
          </Suspense>
        </div>
      </main>
    </>
  );
}

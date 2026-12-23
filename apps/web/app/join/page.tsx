import Link from "next/link";
import { Suspense } from "react";

import JoinFromLink from "@/components/JoinFromLink";
import { Texture, Wordmark } from "@/components/ui/brand";

export const metadata = { title: "Join a trip" };

export default function JoinPage() {
  return (
    <main className="grid min-h-dvh flex-1 md:grid-cols-2">
      <section className="on-dark relative flex flex-col justify-between gap-12 overflow-hidden bg-brand p-6 text-accent md:p-10">
        <Texture variant="grain" />
        <Link href="/" aria-label="Wayfare, home" className="relative w-fit"><Wordmark tone="brand" /></Link>
        <p className="relative max-w-[10ch] text-[clamp(2.75rem,7vw,6rem)] font-bold leading-[0.9] tracking-[-0.035em]" style={{ fontVariationSettings: '"wdth" 82' }}>
          Your friends are already planning.
        </p>
        <p className="relative max-w-sm text-sm leading-relaxed text-paper max-md:hidden">
          Chat, vote on the options and edit the itinerary together. No account needed.
        </p>
      </section>
      <section className="grid content-center px-6 py-12 md:px-10">
        <div className="msg-in mx-auto w-full max-w-sm">
          <h1 className="text-[clamp(1.75rem,3.4vw,2.5rem)] font-semibold leading-[1.05] tracking-[-0.025em]">Join your friends&apos; trip</h1>
          <p className="mb-7 mt-2 text-[15px] text-gray-70">Add your name and you&apos;re in.</p>
          <Suspense fallback={null}>
            <JoinFromLink />
          </Suspense>
        </div>
      </section>
    </main>
  );
}

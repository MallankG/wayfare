import { Suspense } from "react";

import JoinFromLink from "@/components/JoinFromLink";

export default function JoinPage() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center px-6 py-16">
      <p className="text-sm font-medium text-indigo-600">Wayfare</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">Join your friends&apos; trip</h1>
      <p className="mt-2 text-slate-600">Add your name and you&apos;re in: chat, vote on plans and edit the itinerary together.</p>
      <div className="mt-8">
        <Suspense fallback={null}>
          <JoinFromLink />
        </Suspense>
      </div>
    </main>
  );
}

import { Suspense } from "react";

import Workspace from "@/components/Workspace";

export default function TripPage() {
  return (
    <Suspense fallback={<main className="grid flex-1 place-items-center text-sm text-slate-400">Loading…</main>}>
      <Workspace />
    </Suspense>
  );
}

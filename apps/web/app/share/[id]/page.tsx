import { Suspense } from "react";

import Workspace from "@/components/Workspace";

export default function SharePage() {
  return (
    <Suspense fallback={<main className="grid flex-1 place-items-center text-sm text-gray-70/80">Loading…</main>}>
      <Workspace shared />
    </Suspense>
  );
}

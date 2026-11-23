import { Suspense } from "react";

import TemplateView from "@/components/TemplateView";

export default function TemplatePage() {
  return (
    <Suspense fallback={<main className="grid flex-1 place-items-center text-sm text-slate-400">Loading…</main>}>
      <TemplateView />
    </Suspense>
  );
}

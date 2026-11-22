import { Suspense } from "react";

import PrintView from "@/components/PrintView";

export default function PrintPage() {
  return (
    <Suspense fallback={null}>
      <PrintView />
    </Suspense>
  );
}

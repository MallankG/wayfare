import { Suspense } from "react";

import PrintScrapbook from "@/components/PrintScrapbook";

export default function PrintScrapbookPage() {
  return (
    <Suspense fallback={null}>
      <PrintScrapbook />
    </Suspense>
  );
}

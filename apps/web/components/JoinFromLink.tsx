"use client";

import { useSearchParams } from "next/navigation";

import StartTrip from "./StartTrip";

export default function JoinFromLink() {
  return <StartTrip initialCode={useSearchParams().get("code") ?? ""} />;
}

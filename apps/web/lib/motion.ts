"use client";

import { useEffect, useState, useSyncExternalStore, type RefObject } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

/** True when the visitor has asked the system to reduce motion. */
export function useReducedMotion() {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(QUERY);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(QUERY).matches,
    () => false,
  );
}

/** For a tall section with a `sticky` child: which of `steps` equal slices of its scroll the reader is in (0-based). */
export function useScrollStep(ref: RefObject<HTMLElement | null>, steps: number) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const measure = () => {
      const el = ref.current;
      if (!el) return;
      const room = el.offsetHeight - window.innerHeight;
      const progress = room > 0 ? -el.getBoundingClientRect().top / room : 1;
      setStep(Math.min(steps - 1, Math.max(0, Math.floor(progress * steps))));
    };
    measure();
    window.addEventListener("scroll", measure, { passive: true });
    window.addEventListener("resize", measure);
    return () => {
      window.removeEventListener("scroll", measure);
      window.removeEventListener("resize", measure);
    };
  }, [ref, steps]);
  return step;
}

"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Wordmark, type Surface } from "../ui/brand";

const TONE: Record<Surface, { wrap: string; link: string; cta: string; scrim: string }> = {
  dark: { wrap: "on-dark text-paper", link: "text-gray-30 hover:text-paper", cta: "bg-accent text-ink hover:bg-accent-75", scrim: "bg-ink/70" },
  brand: { wrap: "on-dark text-accent", link: "text-accent hover:text-paper", cta: "bg-paper text-brand hover:bg-accent-25", scrim: "bg-brand/80" },
  light: { wrap: "text-ink", link: "text-gray-70 hover:text-ink", cta: "bg-brand text-paper hover:bg-brand-20", scrim: "bg-paper/80" },
};

/** The landing page's fixed bar. It takes its colours from whichever scene (`data-header`) is under it. */
export default function Header() {
  const [surface, setSurface] = useState<Surface>("dark");
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    let frame = 0;
    const read = () => {
      frame = 0;
      setScrolled(window.scrollY > 24);
      for (const el of document.querySelectorAll<HTMLElement>("[data-header]")) {
        const box = el.getBoundingClientRect();
        if (box.top <= 36 && box.bottom > 36) setSurface(el.dataset.header as Surface);
      }
    };
    const queue = () => {
      frame ||= requestAnimationFrame(read);
    };
    queue();
    window.addEventListener("scroll", queue, { passive: true });
    window.addEventListener("resize", queue);
    const scenes = new MutationObserver(queue); // a scene can change colour after the last scroll event
    scenes.observe(document.body, { subtree: true, attributeFilter: ["data-header"] });
    return () => {
      scenes.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", queue);
      window.removeEventListener("resize", queue);
    };
  }, []);

  const tone = TONE[surface];
  const link = `flex h-10 items-center rounded-full px-3 text-[15px] transition-colors ${tone.link}`;
  return (
    <header className={`fixed inset-x-0 top-0 z-50 transition-colors duration-300 ${tone.wrap} ${scrolled ? `${tone.scrim} backdrop-blur-md` : ""}`}>
      <div className="flex h-[4.5rem] items-center gap-2 px-5 md:px-14">
        <Link href="/" aria-label="Wayfare, home" className="mr-auto">
          <Wordmark tone={surface} />
        </Link>
        <nav aria-label="Sections" className="flex items-center gap-1">
          <Link href="/trips" className={`${link} max-sm:hidden`}>Your trips</Link>
          <Link href="/explore" className={link}>Explore</Link>
          <Link href="/#start" className={`ml-1 flex h-10 items-center rounded-full px-4 text-sm font-semibold transition-colors ${tone.cta}`}>
            Plan a trip
          </Link>
        </nav>
      </div>
    </header>
  );
}

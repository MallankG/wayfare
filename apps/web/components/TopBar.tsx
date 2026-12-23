import Link from "next/link";
import { Compass, Map as MapIcon, Plus, UserPlus, type LucideIcon } from "lucide-react";

import { Mark, Wordmark } from "./ui/brand";
import { buttonClass } from "./ui/styles";

type Section = "trips" | "explore" | "join";
const NAV: { id: Section; href: string; label: string; icon: LucideIcon }[] = [
  { id: "trips", href: "/trips", label: "Your trips", icon: MapIcon },
  { id: "explore", href: "/explore", label: "Explore", icon: Compass },
  { id: "join", href: "/join", label: "Join", icon: UserPlus },
];

/** The product shell's bar: wordmark, centred sections, one call to action. On phones the sections float at the bottom. */
export default function TopBar({ active }: { active?: Section }) {
  return (
    <>
      <header className="sticky top-0 z-40 shrink-0 border-b border-line bg-paper/90 backdrop-blur">
        <div className="mx-auto grid h-16 max-w-6xl grid-cols-[1fr_auto_1fr] items-center gap-4 px-5">
          <Link href="/" aria-label="Wayfare, home" className="justify-self-start">
            <Wordmark className="max-sm:hidden" />
            <Mark size={36} className="sm:hidden" />
          </Link>
          <nav aria-label="Sections" className="hidden gap-1 md:flex">
            {NAV.map(({ id, href, label, icon: Icon }) => (
              <Link key={id} href={href} aria-current={active === id ? "page" : undefined}
                className={`flex h-10 items-center gap-2 rounded-full px-3.5 text-[15px] transition-colors ${active === id ? "bg-wash font-semibold text-ink" : "text-gray-70 hover:text-ink"}`}>
                <Icon aria-hidden className="size-4" /> {label}
              </Link>
            ))}
          </nav>
          <Link href="/#start" className={`${buttonClass("primary")} col-start-3 justify-self-end`}>
            <Plus aria-hidden className="size-4" /> Plan a trip
          </Link>
        </div>
      </header>
      <nav aria-label="Sections" className="fixed inset-x-0 bottom-4 z-40 flex justify-center px-4 md:hidden">
        <div className="flex gap-1 rounded-full border border-line bg-paper/95 p-1.5 shadow-lg backdrop-blur">
          {NAV.map(({ id, href, label, icon: Icon }) => (
            <Link key={id} href={href} aria-current={active === id ? "page" : undefined}
              className={`flex h-12 min-w-[4.75rem] flex-col items-center justify-center rounded-full px-2.5 text-[11px] ${active === id ? "bg-wash font-semibold text-ink" : "text-gray-70"}`}>
              <Icon aria-hidden className="size-[18px]" /> {label}
            </Link>
          ))}
        </div>
      </nav>
    </>
  );
}

import Link from "next/link";

import { Wordmark } from "./ui/brand";
import { buttonClass } from "./ui/styles";

/** The product top bar: wordmark, sections, one call to action. `dark` sits over the ink hero. */
export default function TopBar({ dark = false, active }: { dark?: boolean; active?: "explore" }) {
  const link = (on: boolean) =>
    `flex h-10 items-center rounded-full px-3.5 text-[15px] transition-colors ${
      dark ? (on ? "bg-paper/10 font-semibold text-paper" : "text-gray-30 hover:text-paper") : on ? "bg-wash font-semibold text-ink" : "text-gray-70 hover:text-ink"
    }`;
  return (
    <header className={`${dark ? "on-dark absolute inset-x-0 top-0 z-40" : "sticky top-0 z-40 border-b border-line bg-paper/90 backdrop-blur"}`}>
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-5">
        <Link href="/" aria-label="Wayfare, home" className="mr-auto">
          <Wordmark tone={dark ? "dark" : "light"} />
        </Link>
        <nav aria-label="Sections" className="flex items-center gap-1">
          <Link href="/explore" aria-current={active === "explore" ? "page" : undefined} className={link(active === "explore")}>
            Explore
          </Link>
          <Link href="/#start" className={`${buttonClass(dark ? "sun" : "primary")} ml-1 hidden sm:inline-flex`}>
            Plan a trip
          </Link>
        </nav>
      </div>
    </header>
  );
}

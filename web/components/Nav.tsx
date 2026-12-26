"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  { href: "/", name: "Ask" },
  { href: "/compare/", name: "Compare dates" },
  { href: "/quality/", name: "Quality" },
];

export function Nav() {
  const here = usePathname().replace(/\/?$/, "/");
  return (
    <header className="border-b border-line bg-sheet">
      <div className="mx-auto flex max-w-4xl flex-wrap items-baseline gap-x-6 gap-y-1 px-4 py-3">
        <span className="font-serif text-xl font-semibold">CircularTrail</span>
        <nav className="flex gap-5">
          {PAGES.map(({ href, name }) => (
            <Link
              key={href}
              href={href}
              aria-current={here === href ? "page" : undefined}
              className="border-b-2 border-transparent py-1 text-quiet no-underline hover:text-ink aria-[current=page]:border-accent aria-[current=page]:text-ink"
            >
              {name}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}

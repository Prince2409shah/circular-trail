"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { get } from "@/lib/api";

const PAGES = [
  { href: "/", name: "Ask" },
  { href: "/compare/", name: "Compare dates" },
  { href: "/quality/", name: "Quality" },
];

export function Nav() {
  const here = usePathname().replace(/\/?$/, "/");
  const [login, setLogin] = useState(false);
  useEffect(() => {
    get<{ login: boolean }>("/api/session").then((s) => setLogin(s.login), () => {});
  }, []);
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
        {login && (
          <form method="post" action="/logout" className="ml-auto">
            <button className="cursor-pointer py-1 text-quiet hover:text-ink">Log out</button>
          </form>
        )}
      </div>
    </header>
  );
}

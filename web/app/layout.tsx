import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/public-sans";
import "@fontsource-variable/source-serif-4";
import { Nav } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "CircularTrail",
  description: "RBI KYC rules as they were on any date.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-dvh flex-col">
        <Nav />
        <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-6">{children}</main>
        <footer className="mx-auto w-full max-w-4xl px-4 py-6 text-sm text-quiet">
          For learning only. This is not legal advice: check the rule on rbi.org.in before you act on it.
        </footer>
      </body>
    </html>
  );
}

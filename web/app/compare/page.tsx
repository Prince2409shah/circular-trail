"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ClauseName, ComparisonCard, TrailCard } from "@/components/Clause";
import { get } from "@/lib/api";
import type { Comparison, Hit, Trail } from "@/lib/types";
import { DOCUMENTS } from "@/lib/words";

const FIRST_DAY = "2016-02-25";
const today = () => new Date().toLocaleDateString("en-CA"); // 2024-01-31, in local time

type Result = { comparison: Comparison; trail: Trail };

export default function ComparePage() {
  const [instrument, setInstrument] = useState("rbi-md-kyc-2016");
  const [path, setPath] = useState("");
  const [start, setStart] = useState(FIRST_DAY);
  const [end, setEnd] = useState("");
  const [words, setWords] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const show = (key: string, clause: string, from: string, to: string) =>
    run(async () => {
      setResult(null);
      const which = { instrument: key, path: clause.trim() };
      const [comparison, trail] = await Promise.all([
        get<Comparison>("/api/compare", { ...which, start: from, end: to }),
        get<Trail>("/api/trail", { ...which, as_of: to }),
      ]);
      setResult({ comparison, trail });
    });

  // A link from an answer names the clause. The page is built once for everyone, so the
  // address and today's date are only known in the browser.
  useEffect(() => {
    const now = today();
    const given = new URLSearchParams(location.search);
    const key = given.get("instrument");
    const clause = given.get("path");
    setEnd(now);
    if (!key || !clause) return;
    setInstrument(key);
    setPath(clause);
    void show(key, clause, FIRST_DAY, now);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const find = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => setHits(await get<Hit[]>("/api/search", { q: words, as_of: end, limit: "5" })));
  };

  const compare = (e: FormEvent) => {
    e.preventDefault();
    void show(instrument, path, start, end);
  };

  const pick = (h: Hit) => {
    setInstrument(h.instrument_key);
    setPath(h.path);
    setHits(null);
    void show(h.instrument_key, h.path, start, end);
  };

  return (
    <div className="space-y-6">
      <h1 className="font-serif text-3xl font-semibold">Compare a clause on two dates</h1>

      <form onSubmit={compare} className="flex flex-wrap items-end gap-3">
        <label>
          <span className="mb-1 block text-sm">Document</span>
          <select className="field" value={instrument} onChange={(e) => setInstrument(e.target.value)}>
            {Object.entries(DOCUMENTS).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="mb-1 block text-sm">Clause</span>
          <input className="field w-40" required value={path} onChange={(e) => setPath(e.target.value)} />
        </label>
        <label>
          <span className="mb-1 block text-sm">First date</span>
          <input type="date" className="field" required value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label>
          <span className="mb-1 block text-sm">Second date</span>
          <input type="date" className="field" required value={end} onChange={(e) => setEnd(e.target.value)} />
        </label>
        <button className="button" disabled={busy}>
          Compare
        </button>
      </form>

      <form onSubmit={find} className="flex flex-wrap items-end gap-3">
        <label className="min-w-0 flex-1">
          <span className="mb-1 block text-sm">Clause number not known? Find it by words</span>
          <input
            className="field w-full"
            required
            minLength={3}
            maxLength={500}
            value={words}
            onChange={(e) => setWords(e.target.value)}
          />
        </label>
        <button className="button-plain py-2 text-base" disabled={busy}>
          Find
        </button>
      </form>

      <div aria-live="polite" className="space-y-6">
        {busy && <p className="text-quiet">Working…</p>}
        {problem && <p className="rounded-md bg-warn-soft px-3 py-2 text-warn">{problem}</p>}
        {hits?.length === 0 && <p>No clause matches these words.</p>}
        {hits && hits.length > 0 && (
          <ul className="space-y-2">
            {hits.map((h) => (
              <li key={h.instrument_key + h.path}>
                <button type="button" className="button-plain w-full" onClick={() => pick(h)}>
                  <ClauseName clause={h} />
                  <span className="mt-1 line-clamp-2 block text-quiet">{h.text}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {result && (
          <>
            <ComparisonCard comparison={result.comparison} />
            <h2 className="font-serif text-xl font-semibold">Full history</h2>
            <TrailCard trail={result.trail} brief />
          </>
        )}
      </div>
    </div>
  );
}

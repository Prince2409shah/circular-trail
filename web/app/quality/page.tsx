"use client";

import { useEffect, useState } from "react";
import { get } from "@/lib/api";
import { blocks } from "@/lib/markdown";
import type { Report, Usage } from "@/lib/types";

const STAGES: Record<string, string> = {
  expand: "Read the question",
  retrieve: "Search",
  write: "Write the claims",
  verify: "Check for contradictions",
  compare: "Compare two dates",
  trace: "Follow amendments",
  total: "Whole question",
};

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm tabular-nums">
        <thead>
          <tr className="border-b border-line text-left align-bottom">
            {head.map((h, i) => (
              <th key={i} className="py-2 pr-4 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              {row.map((cell, j) => (
                <td key={j} className="py-1.5 pr-4">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReportView({ report }: { report: Report }) {
  const parts = blocks(report.markdown);
  const title = parts.find((p) => p.kind === "heading")?.text ?? report.name;
  return (
    <details className="sheet">
      <summary className="cursor-pointer font-semibold">{title}</summary>
      <div className="mt-3 space-y-3">
        {parts.map((p, i) => {
          if (p.kind === "table") return <Table key={i} head={p.head} rows={p.rows} />;
          if (p.kind === "text") return <p key={i} className="text-sm">{p.text}</p>;
          return p.text === title ? null : <h3 key={i} className="font-semibold">{p.text}</h3>;
        })}
      </div>
    </details>
  );
}

export default function QualityPage() {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [reports, setReports] = useState<Report[]>([]);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    Promise.all([get<Usage>("/api/usage"), get<Report[]>("/api/reports")])
      .then(([u, r]) => {
        setUsage(u);
        setReports(r);
      })
      .catch((e) => setProblem(String(e.message ?? e)));
  }, []);

  if (problem) return <p className="rounded-md bg-warn-soft px-3 py-2 text-warn">{problem}</p>;
  if (!usage) return <p className="text-quiet">Loading…</p>;

  return (
    <div className="space-y-8">
      <h1 className="font-serif text-3xl font-semibold">How well and how fast it works</h1>
      <section className="space-y-3">
        <h2 className="font-serif text-xl font-semibold">Speed on this computer</h2>
        <p>
          {usage.questions} questions so far, {usage.refused} refused, {usage.model_calls} calls to
          the language model, ${usage.cost_usd.toFixed(2)} spent.
        </p>
        {usage.stages.length > 0 && (
          <div className="sheet">
            <Table
              head={["Step", "Questions", "Half are faster than", "95 of 100 are faster than"]}
              rows={usage.stages.map((s) => [
                STAGES[s.stage] ?? s.stage,
                String(s.runs),
                `${s.p50.toFixed(2)} s`,
                `${s.p95.toFixed(2)} s`,
              ])}
            />
          </div>
        )}
      </section>
      <section className="space-y-3">
        <h2 className="font-serif text-xl font-semibold">Test reports</h2>
        {reports.length === 0 && <p>No reports yet.</p>}
        {reports.map((r) => (
          <ReportView key={r.name} report={r} />
        ))}
      </section>
    </div>
  );
}

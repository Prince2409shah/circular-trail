"use client";

import { useRef, useState, type FormEvent } from "react";
import { AnswerView } from "@/components/AnswerView";
import { HitCard } from "@/components/Clause";
import { ask } from "@/lib/api";
import type { Answer, Problem } from "@/lib/types";

type Turn = { question: string; steps: string[]; answer?: Answer; problem?: Problem };

const EXAMPLES = [
  "What shareholding makes someone the beneficial owner of a company?",
  "How has the beneficial owner threshold for a company changed since 2022?",
  "Which circular added the wire transfer section?",
];

// What each finished step was, in the words of a person who waits for it.
const STEPS: Record<string, string> = {
  understand: "Read the question",
  retrieve: "Found the clauses in force on that date",
  write: "Wrote the claims with quotes",
  check: "Checked quotes, numbers and dates",
  verify: "Checked that no clause contradicts a claim",
  broaden: "Found too little, searching wider",
  compare: "Compared the dates",
  trace: "Followed the amendments",
};

const FAILED = "The server cannot be reached. Is it still running?";

function TurnView({ turn }: { turn: Turn }) {
  const working = !turn.answer && !turn.problem;
  return (
    <article className="space-y-4">
      <h2 className="font-serif text-xl font-semibold">{turn.question}</h2>
      {working && (
        <ul role="status" className="space-y-1 text-quiet">
          {turn.steps.map((s, i) => (
            <li key={i}>✓ {STEPS[s] ?? s}</li>
          ))}
          <li className="animate-pulse text-ink motion-reduce:animate-none">Working…</li>
        </ul>
      )}
      {turn.answer && <AnswerView answer={turn.answer} />}
      {turn.problem && (
        <div role="alert" className="space-y-4">
          <p className="rounded-md bg-warn-soft px-3 py-2 text-warn">{turn.problem.message}</p>
          {turn.problem.hits.length > 0 && (
            <>
              <p>No written answer this time. These clauses match your question best:</p>
              {turn.problem.hits.map((h, i) => (
                <HitCard key={i} hit={h} />
              ))}
            </>
          )}
        </div>
      )}
    </article>
  );
}

export default function AskPage() {
  const [question, setQuestion] = useState("");
  const [asOf, setAsOf] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]); // newest first
  const running = useRef<AbortController | null>(null);
  const busy = turns.length > 0 && !turns[0].answer && !turns[0].problem;

  const change = (update: (turn: Turn) => Turn) =>
    setTurns(([newest, ...older]) => [update(newest), ...older]);

  async function send(text: string) {
    if (busy || text.trim().length < 3) return;
    setTurns((old) => [{ question: text.trim(), steps: [] }, ...old]);
    setQuestion("");
    running.current = new AbortController();
    const handlers = {
      onStep: (name: string) => change((t) => ({ ...t, steps: [...t.steps, name] })),
      onAnswer: (answer: Answer) => change((t) => ({ ...t, answer })),
      onProblem: (problem: Problem) => change((t) => ({ ...t, problem })),
    };
    try {
      await ask(text.trim(), asOf, handlers, running.current.signal);
    } catch (e) {
      const stopped = e instanceof DOMException && e.name === "AbortError";
      handlers.onProblem({ message: stopped ? "Stopped." : FAILED, hits: [] });
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void send(question);
  };

  return (
    <div className="space-y-8">
      <h1 className="font-serif text-3xl font-semibold">What did the KYC rules say, and when?</h1>
      <form onSubmit={submit} className="space-y-3">
        <label className="block">
          <span className="mb-1 block font-semibold">Your question</span>
          <textarea
            className="field w-full"
            rows={2}
            maxLength={500}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
            }}
          />
        </label>
        <div className="flex flex-wrap items-end gap-3">
          <label>
            <span className="mb-1 block text-sm">Rules on this date (optional)</span>
            <input
              type="date"
              className="field"
              min="2016-02-25"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
            />
          </label>
          {busy ? (
            <button type="button" className="button" onClick={() => running.current?.abort()}>
              Stop
            </button>
          ) : (
            <button className="button" disabled={question.trim().length < 3}>
              Ask
            </button>
          )}
        </div>
        <p className="text-sm text-quiet">
          Without a date here, the date in your question is used, or today. Each question is
          answered on its own. Do not enter customer data.
        </p>
      </form>
      {turns.length === 0 && (
        <div className="flex flex-col items-start gap-2">
          <p className="text-sm text-quiet">For example:</p>
          {EXAMPLES.map((e) => (
            <button key={e} type="button" className="button-plain" onClick={() => void send(e)}>
              {e}
            </button>
          ))}
        </div>
      )}
      {turns.map((t, i) => (
        <TurnView key={turns.length - i} turn={t} />
      ))}
    </div>
  );
}

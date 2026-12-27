import { eventReader } from "./sse";
import type { Answer, Problem } from "./types";

export type Handlers = {
  onStep: (name: string) => void;
  onAnswer: (answer: Answer) => void;
  onProblem: (problem: Problem) => void;
};

/** What the server said went wrong, in words that can be shown. */
async function reason(reply: Response): Promise<string> {
  if (reply.status === 401) location.assign("/login"); // the session has ended
  try {
    const { detail } = await reply.json();
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  } catch {
    // not JSON: fall through
  }
  return `The server answered with error ${reply.status}.`;
}

export async function ask(question: string, asOf: string, on: Handlers, signal: AbortSignal) {
  const reply = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, as_of: asOf || null }),
    signal,
  });
  if (!reply.ok || !reply.body) return on.onProblem({ message: await reason(reply), hits: [] });

  const read = eventReader();
  const decoder = new TextDecoder();
  const reader = reply.body.getReader();
  let finished = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    for (const { event, data } of read(decoder.decode(value, { stream: true }))) {
      if (event === "step") on.onStep((data as { name: string }).name);
      if (event === "answer") on.onAnswer(data as Answer);
      if (event === "problem") on.onProblem(data as Problem);
      finished ||= event === "answer" || event === "problem";
    }
  }
  if (!finished) on.onProblem({ message: "The connection ended before the answer was ready.", hits: [] });
}

export async function get<T>(path: string, params: Record<string, string> = {}): Promise<T> {
  const reply = await fetch(`${path}?${new URLSearchParams(params)}`);
  if (!reply.ok) throw new Error(await reason(reply));
  return reply.json();
}

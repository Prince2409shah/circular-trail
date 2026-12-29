import Link from "next/link";
import type { Answer, Claim } from "@/lib/types";
import { day, period, plain } from "@/lib/words";
import { ClauseName, compareLink, ComparisonCard, HitCard, TrailCard } from "./Clause";

const HEADLINE: Record<Answer["status"], string> = {
  answered: "",
  partial: "Only part of the question could be answered from the rules.",
  refused: "The rules in this collection do not answer this question.",
  need_date: "Which date do you mean? Set the date above and ask again.",
  compared: "",
  traced: "",
};

/** One claim, with the exact words of the clause that support it beside it. */
function ClaimView({ claim }: { claim: Claim }) {
  return (
    <li className="grid gap-x-6 gap-y-3 border-t border-line pt-4 first:border-0 first:pt-0 md:grid-cols-2">
      <div>
        <p className="leading-relaxed">{claim.text}</p>
        {claim.doubt && (
          <p className="mt-2 rounded-md bg-warn-soft px-3 py-2 text-sm text-warn">
            Please check this one. A second model reads the clause differently.
          </p>
        )}
      </div>
      <figure className="border-l-2 border-accent pl-3">
        <blockquote className="clause">{claim.quote}</blockquote>
        <figcaption className="mt-1 text-sm text-quiet">
          <ClauseName clause={claim} />. In force {period(claim.valid_from, claim.valid_to)}.{" "}
          <Link href={compareLink(claim)}>Compare dates</Link>
        </figcaption>
      </figure>
    </li>
  );
}

export function AnswerView({ answer: a }: { answer: Answer }) {
  const headline = HEADLINE[a.status];
  return (
    <section aria-label="Answer" className="space-y-4">
      {a.status === "compared" ? (
        <p>{plain(a.date_note)}</p>
      ) : (
        a.as_of && (
          <p>
            Rules on <strong>{day(a.as_of)}</strong>{" "}
            <span className="text-quiet">({plain(a.date_note)})</span>
          </p>
        )
      )}
      {headline && <p className="font-semibold">{headline}</p>}
      {a.claims.length > 0 && (
        <ul className="sheet space-y-4">
          {a.claims.map((c, i) => (
            <ClaimView key={i} claim={c} />
          ))}
        </ul>
      )}
      {a.comparisons.map((c, i) => (
        <ComparisonCard key={i} comparison={c} />
      ))}
      {a.claims.length === 0
        ? a.trails.map((t, i) => <TrailCard key={i} trail={t} />)
        : a.trails.length > 0 && (
            <details>
              <summary className="cursor-pointer text-accent">How these clauses changed over time</summary>
              <div className="mt-3 space-y-4">
                {a.trails.map((t, i) => (
                  <TrailCard key={i} trail={t} brief />
                ))}
              </div>
            </details>
          )}
      {a.note && <p className="text-sm">{plain(a.note)}</p>}
      {a.nearest.length > 0 && (
        <details>
          <summary className="cursor-pointer text-accent">
            Show the closest clauses. They may be about something else.
          </summary>
          <div className="mt-3 space-y-4">
            {a.nearest.map((h) => (
              <HitCard key={h.instrument_key + h.path} hit={h} />
            ))}
          </div>
        </details>
      )}
      <p className="text-sm text-quiet">
        {a.removed > 0 &&
          `${a.removed} ${a.removed === 1 ? "sentence was" : "sentences were"} left out because the quote or a number did not match the clause. `}
        {a.seconds.toFixed(1)} s{a.tokens > 0 && `, ${a.tokens.toLocaleString("en-IN")} tokens`}
      </p>
    </section>
  );
}

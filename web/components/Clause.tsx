import Link from "next/link";
import type { Change, Comparison, Edit, Hit, Trail } from "@/lib/types";
import { day, documentName, period, plain } from "@/lib/words";

type Ref = { instrument_key: string; path: string };

/** The page that compares this clause on two dates. */
export const compareLink = (c: Ref) =>
  `/compare/?${new URLSearchParams({ instrument: c.instrument_key, path: c.path })}`;

export function ClauseName({ clause }: { clause: Ref }) {
  return (
    <>
      <span className="font-semibold">Clause {clause.path}</span>, {documentName(clause.instrument_key)}
    </>
  );
}

export function HitCard({ hit }: { hit: Hit }) {
  return (
    <article className="sheet">
      <p className="text-sm">
        <ClauseName clause={hit} />
      </p>
      <p className="clause mt-2">{hit.text}</p>
      <p className="mt-2 text-sm text-quiet">
        In force {period(hit.valid_from, hit.valid_to)}. <Link href={compareLink(hit)}>Compare dates</Link>
      </p>
    </article>
  );
}

/** The changes of one clause, oldest first, with the circular behind each. */
export function Changes({ changes }: { changes: Change[] }) {
  if (!changes.length) return <p className="text-sm text-quiet">No change is recorded for this clause.</p>;
  return (
    <ol className="ml-1.5 border-l-2 border-line">
      {changes.map((c, i) => (
        <li key={i} className="relative pb-4 pl-5 last:pb-0">
          <span className="absolute top-1.5 -left-[7px] size-3 rounded-full border-2 border-sheet bg-accent" />
          <p className="font-semibold">
            {c.effective_on ? day(c.effective_on) : "Date not known"}: {c.kind}
          </p>
          <p className="text-sm">by {c.source_title}</p>
          <p className="text-sm text-quiet">
            Applies to clause {c.path}.
            {c.basis && c.basis !== "explicit" && " The date is worked out, not written in the document."}
          </p>
        </li>
      ))}
    </ol>
  );
}

const STATUS: Record<string, string> = {
  in_force: "In force",
  deleted: "Deleted",
  not_yet: "Not in force yet",
  replaced: "Replaced",
  unknown: "Not known",
};

/** `brief` leaves out what the page already shows: the wording and the link to compare. */
export function TrailCard({ trail, brief = false }: { trail: Trail; brief?: boolean }) {
  const related = [
    { title: "Earlier version in", list: trail.older },
    { title: "Continues in", list: trail.newer },
  ];
  return (
    <article className="sheet space-y-4">
      <div>
        <h3>
          <ClauseName clause={trail} />
        </h3>
        <p className="text-sm text-quiet">
          {STATUS[trail.status] ?? trail.status} on {day(trail.as_of)}
          {trail.valid_from && `. This wording: ${period(trail.valid_from, trail.valid_to)}`}
        </p>
      </div>
      {!brief && trail.text && <p className="clause">{trail.text}</p>}
      {(trail.changes.length > 0 || !trail.predecessor_unknown) && <Changes changes={trail.changes} />}
      {trail.predecessor_unknown && (
        <p className="text-sm">
          This history may be incomplete. The document replaced an older one, and the older version of this clause is not
          known.
        </p>
      )}
      {trail.replaced_by && (
        <p className="text-sm">
          The whole document was replaced by {documentName(trail.replaced_by)} on {day(trail.replaced_on)}.
        </p>
      )}
      {related.map(
        ({ title, list }) =>
          list.length > 0 && (
            <p key={title} className="text-sm">
              {title}:{" "}
              {list.map((r, i) => (
                <span key={r.instrument_key + r.path}>
                  {i > 0 && "; "}
                  <Link href={compareLink(r)}>clause {r.path}</Link> of {documentName(r.instrument_key)}
                </span>
              ))}{" "}
              <span className="text-quiet">(matched by computer)</span>
            </p>
          ),
      )}
      {!brief && (
        <p className="text-sm">
          <Link href={compareLink(trail)}>Compare this clause on two dates</Link>
        </p>
      )}
    </article>
  );
}

/** Old and new wording in one text. del and ins also tell screen readers what changed. */
function Edits({ edits }: { edits: Edit[] }) {
  return (
    <p className="clause">
      {edits.map((e, i) => {
        const text = `${e.text} `;
        if (e.kind === "removed")
          return (
            <del key={i} className="rounded-sm bg-removed-soft text-removed">
              {text}
            </del>
          );
        if (e.kind === "added")
          return (
            <ins key={i} className="rounded-sm bg-added-soft text-added no-underline">
              {text}
            </ins>
          );
        return <span key={i}>{text}</span>;
      })}
    </p>
  );
}

const OUTCOME: Record<string, string> = {
  same: "The wording is the same on both dates.",
  changed: "The wording changed.",
  added: "The clause was added between the two dates.",
  removed: "The clause was removed between the two dates.",
  unknown: "The two dates cannot be compared for this clause.",
};

export function ComparisonCard({ comparison: c }: { comparison: Comparison }) {
  const moved = c.before.instrument_key !== c.after.instrument_key || c.before.path !== c.after.path;
  const single = c.outcome === "removed" ? c.before.text : c.after.text;
  return (
    <article className="sheet space-y-4">
      <div>
        <h3>
          <ClauseName clause={c.before} />
        </h3>
        {moved && (
          <p className="text-sm">
            now <ClauseName clause={c.after} />
          </p>
        )}
        <p className="text-sm text-quiet">
          {day(c.before.as_of)} compared with {day(c.after.as_of)}
        </p>
      </div>
      <p className="font-semibold">{OUTCOME[c.outcome] ?? c.outcome}</p>
      {c.note && <p className="text-sm">{plain(c.note)}.</p>}
      {c.edits.length > 0 ? <Edits edits={c.edits} /> : single && <p className="clause">{single}</p>}
      {c.outcome === "changed" && (
        <p className="text-sm text-quiet">
          <del className="rounded-sm bg-removed-soft px-1 text-removed">removed words</del>{" "}
          <ins className="rounded-sm bg-added-soft px-1 text-added no-underline">added words</ins>
        </p>
      )}
      {c.because.length > 0 && (
        <div className="space-y-2">
          <h4 className="font-semibold">What changed it</h4>
          <Changes changes={c.because} />
        </div>
      )}
    </article>
  );
}

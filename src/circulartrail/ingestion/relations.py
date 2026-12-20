"""Turn a parsed page's footnotes into relation edges (Phase 1.3).

footnotes.read_footnote says what one footnote records. This module adds the page context:

- the target: every provision whose text carries that footnote's marker. One footnote can sit
  on several clauses, and one clause can carry several footnotes.
- the RBI Id of each cited circular, agreed across all footnotes that cite it. When one
  footnote's link disagrees with the majority, its date decides who made the slip:
  * same date as the majority: the link is the slip; it is overruled and reported.
    Footnote 138 of the KYC page is this case: it prints DOR.AML.REC.111/2023-24 dated
    April 28, 2023, exactly like the 60 other REC.111 footnotes, but links Id 12042 where
    they link 12497. Nothing but the link disagrees, so it is attributed to 12497.
  * different date: the printed number is the likelier slip (date and link, two facts,
    against one), so the footnote follows its own link, and is reported. Not seen on the
    pages so far; kept because it is the honest reading if it ever happens.

Output is a plan (FootnoteRelations), not database rows; load.load_relations writes it.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date

from circulartrail.ingestion.footnotes import FootnoteChange, SourceRef, read_footnote
from circulartrail.ingestion.models import ParsedDocument


@dataclass(frozen=True)
class PlannedEdge:
    """One edge: `change.source` acted on clause `target_path` of the page's instrument."""

    target_path: str
    change: FootnoteChange

    @property
    def evidence(self) -> str:
        first_line = self.change.text.split("\n", 1)[0]
        return f"Footnote {self.change.number}: {first_line}"


@dataclass
class FootnoteRelations:
    edges: list[PlannedEdge] = field(default_factory=list)
    # footnote number -> why no edge came from it. Every footnote is in edges or here.
    skipped: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def counts_by_kind(self) -> dict[str, int]:
        """Footnotes (not edges) per change kind, counting each footnote once."""
        seen: dict[str, str] = {}
        for e in self.edges:
            if e.change.change_kind:
                seen[e.change.number] = e.change.change_kind
        return dict(Counter(seen.values()))


def extract_relations(doc: ParsedDocument) -> FootnoteRelations:
    out = FootnoteRelations()
    citing: dict[str, list[str]] = defaultdict(list)
    for p in doc.provisions:
        for ref in p.footnote_refs:
            if p.path not in citing[ref]:
                citing[ref].append(p.path)

    changes = [read_footnote(n) for n in doc.footnotes]
    changes = _reconcile_rbi_ids(changes, out.warnings)

    for ch in changes:
        for w in ch.warnings:
            out.warnings.append(f"footnote {ch.number}: {w}")
        if ch.skip_reason:
            out.skipped[ch.number] = ch.skip_reason
            continue
        targets = citing.get(ch.number, [])
        if not targets:
            out.skipped[ch.number] = "no provision on the page carries this footnote marker"
            continue
        for path in targets:
            out.edges.append(PlannedEdge(path, ch))
    return out


def _reconcile_rbi_ids(changes: list[FootnoteChange], warnings: list[str]) -> list[FootnoteChange]:
    """Give every footnote citing one reference the Id most footnotes link it to.

    Also catches the opposite slip: one Id claimed by two different references.
    """
    votes: dict[str, Counter[int]] = defaultdict(Counter)
    for ch in changes:
        if ch.source and ch.source.rbi_id is not None and ch.source.instrument_type == "circular":
            votes[ch.source.key][ch.source.rbi_id] += 1

    chosen: dict[str, int] = {}
    for key, counter in votes.items():
        (best, n), *rest = counter.most_common()
        if rest and rest[0][1] == n:
            warnings.append(f"{key}: links tie between Ids {sorted(counter)}; no Id recorded")
            continue
        chosen[key] = best
        if rest:
            warnings.append(f"{key}: links disagree {dict(counter)}; using Id {best}")

    owners: dict[int, list[str]] = defaultdict(list)
    for key, rbi_id in chosen.items():
        owners[rbi_id].append(key)
    for rbi_id, keys in owners.items():
        if len(keys) > 1:
            warnings.append(f"Id {rbi_id} claimed by several references {sorted(keys)}; dropped")
            for k in keys:
                del chosen[k]

    dates: dict[str, Counter[date]] = defaultdict(Counter)
    for ch in changes:
        if ch.source and ch.source.instrument_type == "circular" and ch.issued_on:
            dates[ch.source.key][ch.issued_on] += 1

    result = []
    for ch in changes:
        src = ch.source
        if src and src.instrument_type == "circular":
            new_id = chosen.get(src.key)
            own = src.rbi_id
            usual = dates[src.key].most_common(1)[0][0] if dates[src.key] else None
            if own is not None and new_id is not None and own != new_id:
                if ch.issued_on is not None and usual is not None and ch.issued_on != usual:
                    warnings.append(
                        f"footnote {ch.number}: prints {src.reference} dated {ch.issued_on}, "
                        f"but that reference is dated {usual} elsewhere; its link (Id {own}) "
                        "agrees with its date, so the printed number is taken as the slip"
                    )
                    ch = replace(
                        ch,
                        source=SourceRef(
                            key=f"rbi-notification-{own}",
                            reference=f"RBI notification Id {own} (printed as {src.reference})",
                            regulator="RBI",
                            instrument_type="circular",
                            rbi_id=own,
                        ),
                    )
                    result.append(ch)
                    continue
                warnings.append(
                    f"footnote {ch.number}: links Id {own} but cites "
                    f"{src.reference}, which other footnotes link to Id {new_id}"
                )
            if new_id != own:
                ch = replace(ch, source=_with_id(src, new_id))
        result.append(ch)
    return result


def _with_id(source: SourceRef, rbi_id: int | None) -> SourceRef:
    return replace(source, rbi_id=rbi_id)

"""Map clauses of a new instrument to the old instrument it replaced (Phase 1.4).

The 2025 NBFC KYC Directions restate, for NBFCs, the 2016 KYC Master Direction with new
numbering and "RE" renamed "NBFC". Each new clause is matched to its most similar old clause.
A match is kept only if it is similar enough AND clearly better than the runner-up; anything
else stays unmapped (reported), because a wrong EQUIVALENT_TO link would send a user to the
wrong rule. Headings and very short clauses are not mapped: their words match too much.
"""

from dataclasses import dataclass, field

from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.similarity import Matcher, tokens

MIN_SCORE = 0.6
MIN_MARGIN = 0.03
MIN_TOKENS = 5


@dataclass(frozen=True)
class Equivalence:
    new_path: str
    old_path: str
    score: float  # 0..1, stored as the relation's confidence


@dataclass
class MappingResult:
    matches: list[Equivalence] = field(default_factory=list)
    unmapped: dict[str, str] = field(default_factory=dict)  # new path -> reason


def map_clauses(new: ParsedDocument, old: ParsedDocument) -> MappingResult:
    result = MappingResult()
    olds = [p for p in old.provisions if not p.is_deleted and len(tokens(p.text)) >= MIN_TOKENS]
    matcher = Matcher([p.text for p in olds])
    for p in new.provisions:
        if p.is_deleted:
            result.unmapped[p.path] = "deleted"
            continue
        if len(tokens(p.text)) < MIN_TOKENS:
            result.unmapped[p.path] = "too short to match reliably"
            continue
        best, second = matcher.best(p.text)
        if best is None or best.score < MIN_SCORE:
            score = best.score if best else 0.0
            result.unmapped[p.path] = f"no old clause is similar enough (best {score:.2f})"
            continue
        if second is not None and best.score - second.score < MIN_MARGIN:
            result.unmapped[p.path] = (
                f"ambiguous: {olds[best.index].path} {best.score:.2f} vs "
                f"{olds[second.index].path} {second.score:.2f}"
            )
            continue
        result.matches.append(Equivalence(p.path, olds[best.index].path, round(best.score, 4)))
    return result

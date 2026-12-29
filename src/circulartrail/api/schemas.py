"""What the API sends and accepts. The web page's TypeScript types mirror this file."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from circulartrail.answering.pipeline import Answer, CitedClaim
from circulartrail.graph.compare import Comparison
from circulartrail.graph.trail import ClauseTrail
from circulartrail.retrieval.search import Hit


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    as_of: date | None = None  # None: read the date from the question


class ClauseRef(BaseModel):
    instrument_key: str
    path: str


class ClaimOut(ClauseRef):
    text: str
    quote: str
    valid_from: date
    valid_to: date | None
    doubt: str

    @classmethod
    def of(cls, c: CitedClaim) -> "ClaimOut":
        return cls.model_validate(c, from_attributes=True)


class ChangeOut(BaseModel):
    kind: str
    path: str
    effective_on: date | None
    source_title: str
    basis: str | None  # "explicit" = the date is written in the document
    evidence: str  # the footnote that says so


class RelatedClause(ClauseRef):
    confidence: float


class TrailOut(ClauseRef):
    as_of: date
    status: str
    text: str | None
    valid_from: date | None
    valid_to: date | None
    changes: list[ChangeOut]
    older: list[RelatedClause]
    newer: list[RelatedClause]
    replaced_by: str | None
    replaced_on: date | None
    predecessor_unknown: bool  # earlier changes of this rule may be missing

    @classmethod
    def of(cls, t: ClauseTrail) -> "TrailOut":
        v = t.version
        return cls(
            instrument_key=t.instrument_key,
            path=t.path,
            as_of=t.as_of,
            status=t.status,
            text=v.text if v else None,
            valid_from=v.valid_from if v else None,
            valid_to=v.valid_to if v else None,
            changes=[ChangeOut.model_validate(c, from_attributes=True) for c in t.changes],
            older=[RelatedClause.model_validate(c, from_attributes=True) for c in t.older],
            newer=[RelatedClause.model_validate(c, from_attributes=True) for c in t.newer],
            replaced_by=t.replaced_by,
            replaced_on=t.replaced_on,
            predecessor_unknown=t.predecessor_unknown,
        )


class EditOut(BaseModel):
    kind: Literal["same", "removed", "added"]
    text: str


class ComparisonOut(BaseModel):
    before: TrailOut
    after: TrailOut
    outcome: str
    edits: list[EditOut]
    because: list[ChangeOut]
    note: str

    @classmethod
    def of(cls, c: Comparison) -> "ComparisonOut":
        return cls(
            before=TrailOut.of(c.before),
            after=TrailOut.of(c.after),
            outcome=c.outcome,
            edits=[EditOut.model_validate(e, from_attributes=True) for e in c.edits],
            because=[ChangeOut.model_validate(x, from_attributes=True) for x in c.because],
            note=c.note,
        )


class HitOut(ClauseRef):
    text: str
    valid_from: date
    valid_to: date | None

    @classmethod
    def of(cls, h: Hit) -> "HitOut":
        return cls.model_validate(h, from_attributes=True)


NEAREST = 3  # clauses shown under a refusal


class AnswerOut(BaseModel):
    question: str
    status: str
    as_of: date | None
    date_note: str
    note: str
    claims: list[ClaimOut]
    removed: int  # claims that failed the checks
    trails: list[TrailOut]
    comparisons: list[ComparisonOut]
    nearest: list[HitOut]  # only under a refusal: what the search found closest
    seconds: float
    tokens: int

    @classmethod
    def of(cls, a: Answer) -> "AnswerOut":
        return cls(
            question=a.question,
            status=a.status,
            as_of=a.as_of,
            date_note=a.date_note,
            note=a.note,
            claims=[ClaimOut.of(c) for c in a.claims],
            removed=len(a.dropped),
            trails=[TrailOut.of(t) for t in a.trails],
            comparisons=[ComparisonOut.of(c) for c in a.comparisons],
            nearest=[HitOut.of(h) for h in a.sources[:NEAREST]] if a.status == "refused" else [],
            seconds=round(sum(s.seconds for s in a.steps if not s.cached), 2),
            tokens=sum(s.input_tokens + s.output_tokens for s in a.steps),
        )


class StepOut(BaseModel):
    name: str


class ProblemOut(BaseModel):
    """The language model is not usable. The search still works, so its hits come along."""

    message: str
    hits: list[HitOut]


class ReportOut(BaseModel):
    name: str
    markdown: str


class SessionOut(BaseModel):
    login: bool  # the server has a login, so there is something to log out of


class HealthOut(BaseModel):
    ok: bool
    database: bool
    search_index: bool
    language_model: bool  # a key is set; whether it still has quota shows only when asking

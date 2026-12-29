"""The parser's output contract.

Everything after parsing (JSON snapshots, the loader, Phase 1.3 amendment extraction) reads
these models, never raw HTML. A SEBI parser later only has to produce the same shapes.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PARSER_VERSION = "1.2.0"

LabelSource = Literal["text", "synthesised"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FootnoteLink(_Frozen):
    """A hyperlink inside a footnote, usually to the amending circular."""

    text: str
    href: str
    circular_id: int | None = None  # the Id=NNNNN in an RBI notification URL


class ParsedFootnote(_Frozen):
    """One footnote, matched by the number shown on the page (not by its HTML anchor)."""

    number: str
    text: str
    links: list[FootnoteLink] = Field(default_factory=list)


class ParsedProvision(_Frozen):
    """One addressable unit of text: a paragraph, sub-clause or list item.

    path    stable address inside the instrument, e.g. "63(9)(a)" or "Annex I/3"
    ordinal 1-based position in the document; the only correct sort key
    """

    path: str
    ordinal: int = Field(ge=1)
    label: str
    label_source: LabelSource
    heading: str | None = None
    text: str
    chapter: str | None = None
    annex: str | None = None
    footnote_refs: list[str] = Field(default_factory=list)
    is_deleted: bool = False


class ParsedDocument(_Frozen):
    doc_key: str
    source_sha256: str
    parser_version: str = PARSER_VERSION
    title: str
    reference_lines: list[str] = Field(default_factory=list)
    issued_on: date | None = None
    updated_as_on: date | None = None
    provisions: list[ParsedProvision]
    footnotes: list[ParsedFootnote] = Field(default_factory=list)
    # Anything the parser was unsure about. Never silently guess: record it here.
    warnings: list[str] = Field(default_factory=list)

    def top_level_numbers(self) -> list[str]:
        """Main-body paragraph numbers in document order, e.g. ["1", "2", "5A", ...]."""
        return [
            p.path
            for p in self.provisions
            if p.annex is None and p.path[:1].isdigit() and "(" not in p.path
        ]

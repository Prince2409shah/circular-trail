"""Stage 2: flat blocks -> numbered provisions, with a small state machine.

State: where we are (introduction, main body, an annex, after the signature), the current
top-level paragraph number, and a stack of open sub-levels such as [(1), (iv), (a)].

Each block does exactly one thing:
  chapter heading  -> new chapter, close the open paragraph
  annex heading    -> new annex, numbering restarts
  numbered para    -> new top-level provision ("5A")
  labelled para    -> new sub-provision ("5A(b)(ii)") using the stack
  list item        -> new sub-provision with a synthesised label, or a bullet line
  anything else    -> continues the current provision (provisos, explanations, tables)
"""

import re
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Literal

from circulartrail.ingestion.html_rbi import Block, RawPage
from circulartrail.ingestion.models import LabelSource, ParsedDocument, ParsedProvision

Style = Literal["arabic", "alpha", "roman", "upper"]

INTRODUCTION = "Introduction"

# Case-insensitive word, case-sensitive numeral: "Annex IDigital KYC" is Annex I, and
# "Chapter in ..." is not a chapter.
_DASH = r"\-\u2013\u2014"  # hyphen, en dash, em dash
_CHAPTER = re.compile(rf"^(?i:chapter)[\s{_DASH}]*([IVXL]+)\b[\s{_DASH}:.]*(.*)$")
_ANNEX = re.compile(rf"^(?i:annex(?:ure)?)[\s{_DASH}]*([IVXL]+)(?![a-z])[\s{_DASH}:.]*(.*)$")
_SECTION = re.compile(rf"^(?:[A-Z]\.\s|Part[\s{_DASH}]+[IVX]+\b)")
_SIGNATURE = re.compile(
    r"^\([A-Z][A-Za-z .]+\)\s*(?:Principal\s+)?(?:Chief\s+General\s+Manager|General\s+Manager"
    r"|Executive\s+Director|Deputy\s+Governor)",
)
# Top-level numbers: "5.", "5A.", "33B." ; annexes also use "11.3".
_NUMBER = re.compile(r"^(\d{1,3}[A-Z]{0,2})\.(?=\s|\(|$)\s*|^(\d{1,3}[A-Z]{1,2})(?=\s)\s*")
_DECIMAL = re.compile(r"^(\d{1,3}\.\d{1,2})(?=\s)\s*")
# Sub-clause labels, in the shapes RBI uses: (a) (iv) (1) (A)  a) iv)  a. iv. A.  and a bare
# roman numeral before a quoted definition (xi, then an opening quote).
_LABEL = re.compile(
    r"""^(?:
        \((?P<paren>[a-z]{1,2}|[ivxlc]{1,7}|\d{1,2}[A-Z]?|[A-Z])\)
      | (?P<close>[a-z]{1,2}|[ivxlc]{1,7})\)
      | (?P<dot>[a-z]{1,2}|[ivxlc]{1,7}|[A-Z])\.(?=\s)
      | (?P<bare>[ivx]{2,7})(?=\s+[\u201c"\u2018'A-Z])
    )\s*""",
    re.VERBOSE,
)
_ROMAN = re.compile(r"^(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$")
_DELETED = re.compile(r"^deleted\b[\s.]*$", re.IGNORECASE)


def to_roman(n: int) -> str:
    out = []
    for value, sym in (
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ):
        while n >= value:
            out.append(sym)
            n -= value
    return "".join(out)


def from_roman(s: str) -> int:
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total = 0
    for a, b in zip(s, s[1:] + " ", strict=True):
        v = values[a]
        total += -v if b != " " and values.get(b, 0) > v else v
    return total


def to_alpha(n: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa, 28 -> bb (RBI doubles the letter)."""
    letter = chr(ord("a") + (n - 1) % 26)
    return letter * ((n - 1) // 26 + 1)


def synthesise(list_type: str, index: int) -> tuple[Style, str]:
    if list_type == "a":
        return "alpha", to_alpha(index)
    if list_type == "A":
        return "upper", to_alpha(index).upper()
    if list_type in ("i", "I"):
        return "roman", to_roman(index)
    return "arabic", str(index)


Form = Literal["paren", "close", "dot", "list"]  # (a)  a)  a.  <ol> item

_FIRST = {"a", "i", "1", "A"}
_CONTINUATION_WORDS = ("provided", "explanation", "illustration", "note", "further", "it is")


@dataclass
class Level:
    """One open level of numbering. Style AND form identify a level: in the 2016 Direction
    "(a)" and "a." are different levels (3(a)(iv) "Beneficial Owner" has a. b. c. d. under it).
    """

    style: Style
    label: str
    form: Form = "paren"
    synthetic: bool = False


def _next_alpha(label: str) -> set[str]:
    if len(label) == 1 and label != "z":
        return {chr(ord(label) + 1)}
    if label == "z":
        return {"aa", "za"}
    return {label[0] + chr(ord(label[-1]) + 1), chr(ord(label[0]) + 1) * len(label)}


def resolve_style(token: str, stack: list[Level], form: Form = "paren") -> Style:
    """Decide what kind of label a token is. Only (i), (v), (x) are truly ambiguous.

    (i) right after (h) continues the letters; (v) after (iv) continues the numerals.
    Levels written in the same form are the evidence; with none, (i) starts a roman level.
    """
    if token.isdigit() or token[:-1].isdigit():
        return "arabic"
    if token.isupper():
        return "upper"
    is_roman = bool(_ROMAN.match(token)) and (len(token) > 1 or token in "ivx")
    is_alpha = len(token) == 1 or (len(token) == 2 and not is_roman)
    if is_roman and not is_alpha:
        return "roman"
    if is_alpha and not is_roman:
        return "alpha"
    same_form = [lv for lv in stack if lv.form == form] or stack
    alpha = next((lv for lv in reversed(same_form) if lv.style == "alpha"), None)
    roman = next((lv for lv in reversed(same_form) if lv.style == "roman"), None)
    if alpha is not None and token in _next_alpha(alpha.label):
        return "alpha"
    if roman is not None and token == to_roman(from_roman(roman.label) + 1):
        return "roman"
    if token == "i":
        return "roman"
    return "alpha" if alpha is not None else "roman"


@dataclass
class _Draft:
    path: str
    label: str
    label_source: LabelSource
    heading: str | None
    chapter: str | None
    annex: str | None
    parts: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)


@dataclass
class _ListContext:
    style: Style | None  # None for a bullet list
    parent_stack: list[Level]
    parent_index: int | None


class Segmenter:
    def __init__(self, blocks: list[Block]) -> None:
        self.blocks = blocks
        has_chapters = any(b.kind == "p" and b.is_head and _CHAPTER.match(b.text) for b in blocks)
        self.mode: Literal["intro", "body", "annex", "end"] = "intro" if has_chapters else "body"
        self.chapter: str | None = None
        self.annex: str | None = None
        self.top: str | None = None
        self.last_top_int = 0
        self.stack: list[Level] = []
        self.lists: list[_ListContext] = []
        self.pending_heading: str | None = None
        self.drafts: list[_Draft] = []
        self.paths: set[str] = set()
        self.current: int | None = None
        self.after_text = False  # plain text was appended since the last label
        self.warnings: list[str] = []

    # --- provision helpers -----------------------------------------------------------------

    def _base(self) -> str:
        if self.annex is not None:
            prefix = f"Annex {self.annex}"
            return f"{prefix}/{self.top}" if self.top else prefix
        return self.top or INTRODUCTION

    def _path(self) -> str:
        base = self._base()
        labels = "".join(f"({lv.label})" for lv in self.stack)
        if self.annex is not None and not self.top and labels:
            return f"{base}/{labels}"
        return base + labels

    def _new(
        self, label: str, source: LabelSource, heading: str | None, text: str, refs: list[str]
    ) -> None:
        path = self._path()
        if path in self.paths:
            n = 2
            while f"{path}#{n}" in self.paths:
                n += 1
            if source == "synthesised":
                # Two unlabelled lists under one clause, e.g. 23 has (i)-(iii) and later
                # (a)-(i): the page itself gives both an "(i)". Not a parser error.
                self.warnings.append(f"two lists share the label {path!r}; stored as {path}#{n}")
            else:
                self.warnings.append(f"duplicate path {path!r}; stored as {path}#{n}")
            path = f"{path}#{n}"
        self.paths.add(path)
        self.drafts.append(
            _Draft(
                path,
                label,
                source,
                heading,
                self.chapter,
                self.annex,
                [text] if text else [],
                list(refs),
            )
        )
        self.current = len(self.drafts) - 1

    def _append(self, text: str, refs: list[str]) -> None:
        if self.current is None:
            if self.mode == "annex":
                self._new(f"Annex {self.annex}", "text", None, text, refs)
                return
            self.stack = []
            self._new(INTRODUCTION, "text", None, text, refs)
            return
        draft = self.drafts[self.current]
        if text:
            draft.parts.append(text)
            if not text.lower().startswith(_CONTINUATION_WORDS) and not text.startswith("\u2022"):
                self.after_text = True
        draft.refs.extend(refs)

    # --- block handlers --------------------------------------------------------------------

    def _structural(self, b: Block, nxt: Block | None = None) -> bool:
        """Chapter, annex, section heading or signature. Returns True if handled."""
        text = b.text
        if len(text) < 200 and (m := _CHAPTER.match(text)) and (b.is_head or b.centered):
            self.mode, self.chapter, self.annex = "body", f"Chapter {m[1].upper()}", None
            self.top, self.stack, self.lists, self.current = None, [], [], None
            return True
        if (
            len(text) < 400
            and (m := _ANNEX.match(text))
            and (b.is_head or b.centered)
            and self.mode != "intro"
        ):
            self.mode, self.annex, self.chapter = "annex", m[1].upper(), None
            self.top, self.stack, self.lists = None, [], []
            self._new(f"Annex {self.annex}", "text", m[2] or None, "", b.refs)
            return True
        if self.mode == "body" and _SIGNATURE.match(text):
            self.mode, self.current = "end", None
            return True
        if (
            self.mode == "body"
            and b.is_head
            and (
                (_SECTION.match(text) and self._section_not_clause(text, nxt))
                or (b.centered and not _NUMBER.match(text))
            )
        ):
            # "B. Applicability", "Part II - ...", or a chapter's title on its own line.
            self.pending_heading = text
            return True
        # The word "Introduction" on its own line adds nothing to the introduction text.
        return self.mode == "intro" and b.is_head and text.lower().startswith("introduction")

    def _section_not_clause(self, text: str, nxt: Block | None) -> bool:
        """'B. Applicability' before paragraph 3 is a section heading; 'B. Responsibilities
        of ordering RE ...' inside paragraph 64, followed by 'i. Ordering RE:', is clause 64(B).
        The next block decides: a new numbered paragraph means it was a section heading.
        """
        if text.startswith("Part") or self.top is None or nxt is None:
            return True
        return bool(_NUMBER.match(nxt.text) or _CHAPTER.match(nxt.text))

    def _numbered(self, b: Block) -> bool:
        m = _NUMBER.match(b.text)
        if m is None and self.mode == "annex":
            m = _DECIMAL.match(b.text)
        if m is None:
            return False
        number, rest = next(g for g in m.groups() if g), b.text[m.end() :]
        if self.mode == "body":
            as_int = int(re.match(r"\d+", number)[0])  # type: ignore[index]
            if as_int < self.last_top_int:
                self.warnings.append(
                    f"number {number} after {self.top} looks out of order; kept as text"
                )
                return False
            self.last_top_int = as_int
        self.top, self.stack, self.lists, self.after_text = number, [], [], False
        heading = rest if b.is_head else self.pending_heading
        self.pending_heading = None
        inner = _LABEL.match(rest)
        if inner and not b.is_head:
            # "4. (a) There shall be ..." -> an empty "4" and then "4(a)".
            self._new(number, "text", heading, "", b.refs)
            self._labelled(Block("p", rest, []), inner)
            return True
        self._new(number, "text", heading, rest, b.refs)
        return True

    def _labelled(self, b: Block, m: re.Match[str]) -> None:
        token = next(g for g in m.groups() if g)
        form: Form = "paren" if m["paren"] else "close" if m["close"] else "dot"
        style = resolve_style(token, self.stack, form)
        rest = b.text[m.end() :]
        same = next(
            (
                i
                for i in range(len(self.stack) - 1, -1, -1)
                if self.stack[i].style == style and self.stack[i].form == form
            ),
            None,
        )
        floor = len(self.lists[-1].parent_stack) if self.lists else 0
        if same is not None and same >= floor:
            self.stack = self.stack[:same]
        elif self._starts_new_group(token, rest, b):
            # "...shall adhere to the following:" then "a) V-CIP Infrastructure": a new
            # group of the top-level paragraph, not a child of the clause before it.
            self.stack = []
        self.stack.append(Level(style, token, form))
        self.after_text = False
        self._new(token, "text", rest if b.is_head else None, rest, b.refs)

    def _starts_new_group(self, token: str, rest: str, b: Block) -> bool:
        heading_like = b.is_head or (
            len(rest) <= 60 and rest[:1].isupper() and not rest.rstrip().endswith((".", ";", ","))
        )
        return token in _FIRST and heading_like and self.after_text and bool(self.stack)

    def _list_item(self, b: Block) -> None:
        ctx = self.lists[-1] if self.lists else None
        if ctx is None or ctx.style is None:
            self._append(f"• {b.text}" if b.text else "", b.refs)
            return
        style, label = synthesise(b.list_type or "1", b.item_index)
        source: LabelSource = "synthesised"
        text = b.text
        m = _LABEL.match(text)
        if m and next(g for g in m.groups() if g) == label:
            source, text = "text", text[m.end() :]
        self.stack = [*ctx.parent_stack, Level(style, label, "list", synthetic=True)]
        self._new(label, source, None, text, b.refs)

    def run(self) -> list[ParsedProvision]:
        texts = [i for i, b in enumerate(self.blocks) if b.kind == "p" and b.text]
        following = {a: self.blocks[b] for a, b in pairwise(texts)}
        for i, b in enumerate(self.blocks):
            if self.mode == "end":
                continue
            if b.kind == "list_start":
                style = None if b.list_type == "bullet" else synthesise(b.list_type or "1", 1)[0]
                self.lists.append(_ListContext(style, list(self.stack), self.current))
                continue
            if b.kind == "list_end":
                if self.lists:
                    ctx = self.lists.pop()
                    if ctx.style is not None:
                        self.stack, self.current = ctx.parent_stack, ctx.parent_index
                continue
            if b.kind == "li":
                if self.mode == "intro":
                    self._append(b.text, b.refs)
                else:
                    self._list_item(b)
                continue
            if b.kind == "table":
                if self.mode != "intro" or self.current is not None:
                    self._append(b.text, b.refs)
                continue
            if not b.text:
                self._append("", b.refs)
                continue
            if self._structural(b, following.get(i)):
                continue
            if self.mode == "intro":
                self._append(b.text, b.refs)
                continue
            if self._numbered(b):
                continue
            m = _LABEL.match(b.text)
            if m and (self.top is not None or self.mode == "annex"):
                self._labelled(b, m)
                continue
            self._append(b.text, b.refs)
        return self._finish()

    def _finish(self) -> list[ParsedProvision]:
        out = []
        for i, d in enumerate(self.drafts, start=1):
            text = "\n".join(d.parts)
            out.append(
                ParsedProvision(
                    path=d.path,
                    ordinal=i,
                    label=d.label,
                    label_source=d.label_source,
                    heading=d.heading,
                    text=text,
                    chapter=d.chapter,
                    annex=d.annex,
                    footnote_refs=d.refs,
                    is_deleted=bool(_DELETED.match(text)),
                )
            )
        return out


def segment(page: RawPage, doc_key: str, sha256: str) -> ParsedDocument:
    seg = Segmenter(page.blocks)
    provisions = seg.run()
    warnings = [*page.warnings, *seg.warnings]
    known = {f.number for f in page.footnotes}
    cited = {r for p in provisions for r in p.footnote_refs}
    for ref in sorted(cited - known, key=lambda r: (len(r), r)):
        warnings.append(f"footnote marker {ref} has no footnote")
    for num in sorted(known - cited, key=lambda r: (len(r), r)):
        warnings.append(f"footnote {num} is never cited in the body")
    return ParsedDocument(
        doc_key=doc_key,
        source_sha256=sha256,
        title=page.title,
        reference_lines=page.header_lines,
        issued_on=page.issued_on,
        updated_as_on=page.updated_as_on,
        provisions=provisions,
        footnotes=page.footnotes,
        warnings=warnings,
    )

"""Stage 1 of parsing an RBI notification page: HTML tree -> flat list of blocks.

Only DOM work happens here (find the body cell, strip footnote markers, flatten lists).
Deciding what a block *means* (new paragraph, sub-clause, continuation) is segment.py's job.
"""

import copy
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString

from circulartrail.ingestion.models import FootnoteLink, ParsedFootnote

BlockKind = Literal["p", "li", "table", "list_start", "list_end"]

_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_CONTAINERS = {"div", "center", "blockquote", "form", "span", "font", "b", "strong", "u", "em"}
_BLOCK_TAGS = {"p", "li", "ol", "ul", "table", "div", "center", "blockquote"} | _HEADINGS
_DATE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+(\d{1,2}),\s*(\d{4})"
)
_CIRCULAR_ID = re.compile(r"[?&]Id=(\d+)", re.IGNORECASE)
_WS = re.compile(r"[ \t\r\f\v\u00a0]+")


@dataclass
class Block:
    kind: BlockKind
    text: str = ""
    refs: list[str] = field(default_factory=list)  # footnote numbers cited in this block
    is_head: bool = False  # RBI marks headings with class="head"
    centered: bool = False
    list_type: str | None = None  # list_start: "1", "a", "A", "i", "I" or "bullet"
    item_index: int = 0  # li: 1-based position in its list


@dataclass
class RawPage:
    title: str
    header_lines: list[str]
    updated_as_on: date | None
    issued_on: date | None
    blocks: list[Block]
    footnotes: list[ParsedFootnote]
    warnings: list[str]


class PageStructureError(ValueError):
    """The page does not have the structure this parser was written for."""


def clean(text: str) -> str:
    lines = [_WS.sub(" ", line).strip() for line in text.split("\n")]
    return " ".join(line for line in lines if line)


def parse_date(text: str) -> date | None:
    m = _DATE.search(text)
    if not m:
        return None
    return datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%B %d %Y").date()


def text_and_refs(el: Tag) -> tuple[str, list[str]]:
    """Text of an element with <sup> footnote markers removed and returned separately.

    Markers must go first: '<sup>34</sup>5A.' would otherwise read as paragraph '345A'.
    """
    el = copy.copy(el)
    refs = []
    for sup in el.find_all("sup"):
        mark = sup.get_text(strip=True)
        if mark:
            refs.append(mark)
        sup.decompose()
    for br in el.find_all("br"):
        br.replace_with("\n")
    return clean(el.get_text()), refs


def _classes(el: Tag) -> list[str]:
    value = el.get("class")
    if value is None:
        return []
    return value if isinstance(value, list) else str(value).split()


def _is_centered(el: Tag) -> bool:
    return str(el.get("align", "")).lower() == "center"


def find_body(soup: BeautifulSoup) -> Tag:
    """The regulation sits in one cell of table.td; menus and archives live elsewhere."""
    cells = soup.select("table.td td")
    if not cells:
        raise PageStructureError("no 'table.td td' cell: not an RBI notification page?")
    return max(cells, key=lambda c: len(c.get_text()))


def _list_type(el: Tag) -> str:
    if el.name == "ul":
        return "bullet"
    declared = el.get("type")
    if declared is None:
        first = el.find("li")
        declared = first.get("type") if isinstance(first, Tag) else None
    return str(declared) if declared else "1"


def _list_items(el: Tag) -> list[Tag]:
    """Direct items of a list, looking through wrappers: RBI colours amended items with
    <ol><li>..</li><span style="color: Orchid"><li>..</li></span></ol>, which is invalid HTML
    but is how the page marks a change. A wrapper without items is returned as is.
    """
    items: list[Tag] = []
    for child in el.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "li" or child.name in ("ol", "ul"):
            items.append(child)
            continue
        inner = [li for li in child.find_all("li") if li.find_parent(["ol", "ul"]) is el]
        items.extend(inner or [child])
    return items


class _Flattener:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self.footnote_tags: list[Tag] = []  # p.footnote and the paragraphs that continue them
        self.in_footnotes = False

    def emit_p(self, el: Tag) -> None:
        if "footnote" in _classes(el):
            self.in_footnotes = True
        if self.in_footnotes:
            self.footnote_tags.append(el)
            return
        text, refs = text_and_refs(el)
        if text or refs:
            self.blocks.append(Block("p", text, refs, "head" in _classes(el), _is_centered(el)))

    def walk(self, node: Tag) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                if child.strip() and not self.in_footnotes and type(child) is NavigableString:
                    self.blocks.append(Block("p", clean(str(child))))
                continue
            if not isinstance(child, Tag) or child.name in ("script", "style"):
                continue
            name = child.name
            if name == "p" or name in _HEADINGS:
                self.emit_p(child)
            elif name in ("ol", "ul"):
                self.walk_list(child)
            elif name == "table":
                if not self.in_footnotes:
                    self.emit_table(child)
            elif name in _CONTAINERS or name in ("td", "tr", "tbody"):
                if child.find(_BLOCK_TAGS):
                    self.walk(child)
                else:
                    self.emit_p(child)
            elif name == "hr":
                continue
            else:
                self.emit_p(child)

    def walk_list(self, el: Tag) -> None:
        if self.in_footnotes:
            # A list inside a footnote (old wording quoted in full) continues that footnote.
            self.footnote_tags.extend(el.find_all("li"))
            return
        kind = _list_type(el)
        self.blocks.append(Block("list_start", list_type=kind))
        start = int(str(el.get("start", "1")) or 1) if str(el.get("start", "1")).isdigit() else 1
        index = start - 1
        for li in _list_items(el):
            if li.name != "li":
                # Stray markup between items (seen in RBI pages): keep it with the last item.
                text, refs = text_and_refs(li)
                if (text or refs) and self.blocks and self.blocks[-1].kind == "li":
                    last = self.blocks[-1]
                    last.text = f"{last.text}\n{text}" if text else last.text
                    last.refs.extend(refs)
                elif text or refs:
                    self.blocks.append(Block("p", text, refs))
                continue
            index += 1
            value = li.get("value")
            if value is not None and str(value).isdigit():
                index = int(str(value))
            nested = li.find_all(["ol", "ul"], recursive=False)
            own = copy.copy(li)
            for sub in own.find_all(["ol", "ul"]):
                sub.decompose()
            text, refs = text_and_refs(own)
            self.blocks.append(Block("li", text, refs, item_index=index, list_type=kind))
            for sub in nested:
                self.walk_list(sub)
        self.blocks.append(Block("list_end", list_type=kind))

    def emit_table(self, el: Tag) -> None:
        rows = []
        all_refs: list[str] = []
        for tr in el.find_all("tr"):
            cells = []
            for td in tr.find_all(["td", "th"], recursive=False):
                text, refs = text_and_refs(td)
                all_refs.extend(refs)
                cells.append(text)
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            self.blocks.append(Block("table", "\n".join(rows), all_refs))


def parse_footnotes(tags: list[Tag]) -> tuple[list[ParsedFootnote], list[str]]:
    """Footnotes are matched by the number shown on the page, not by the anchor id.

    The anchors are unreliable (A has links to #FA3 for footnote 2); the visible number is
    what a reader sees and what the body's <sup> markers carry.
    """
    notes: list[dict[str, object]] = []
    warnings: list[str] = []
    for tag in tags:
        links = [
            FootnoteLink(
                text=clean(a.get_text()),
                href=str(a["href"]),
                circular_id=int(m[1]) if (m := _CIRCULAR_ID.search(str(a["href"]))) else None,
            )
            for a in tag.find_all("a", href=True)
            if not str(a["href"]).startswith("#")
        ]
        first_sup = tag.find("sup")
        number = first_sup.get_text(strip=True) if isinstance(first_sup, Tag) else ""
        text, _ = text_and_refs(tag)
        if "footnote" in _classes(tag) and number:
            notes.append({"number": number, "text": text, "links": links})
        elif notes and text:
            # A footnote that runs over several paragraphs (old wording quoted in full).
            last = notes[-1]
            last["text"] = f"{last['text']}\n{text}"
            last["links"] = [*last["links"], *links]  # type: ignore[misc]
        elif text:
            warnings.append(f"text in footnote area with no footnote number: {text[:60]!r}")
    seen: set[str] = set()
    result = []
    for n in notes:
        num = str(n["number"])
        if num in seen:
            warnings.append(f"footnote {num} appears twice; keeping both")
        seen.add(num)
        result.append(ParsedFootnote.model_validate(n))
    return result, warnings


def _strip_updated(title: str) -> str:
    return clean(re.sub(r"\(\s*Updated as on[^)]*\)", "", title))


def read_page(html: bytes) -> RawPage:
    soup = BeautifulSoup(html, "lxml")
    body = find_body(soup)

    header = [clean(t.get_text()) for t in soup.select("td.tableheader")]
    header = [h for h in header if h and not re.fullmatch(r"\(\s*[\d.]+\s*kb\s*\)", h, re.I)]
    page_title = header[0] if header else ""
    updated_as_on = (
        parse_date(page_title.split("Updated as on", 1)[1])
        if ("Updated as on" in page_title)
        else None
    )

    flat = _Flattener()
    flat.walk(body)
    footnotes, warnings = parse_footnotes(flat.footnote_tags)

    # Everything up to the first centred heading is the letterhead: reference, date, title.
    blocks = flat.blocks
    title_at = next(
        (i for i, b in enumerate(blocks) if b.kind == "p" and b.is_head and b.centered), None
    )
    if title_at is None:
        raise PageStructureError("no centred heading found for the title")
    header_lines = [b.text for b in blocks[:title_at] if b.kind == "p" and b.text]
    title = _strip_updated(blocks[title_at].text) or _strip_updated(page_title)
    issued_on = next((d for line in header_lines if (d := parse_date(line))), None)
    if updated_as_on is None:
        updated_as_on = next(
            (
                parse_date(line.split("Updated as on", 1)[1])
                for line in [*header_lines, blocks[title_at].text]
                if "Updated as on" in line
            ),
            None,
        )
    return RawPage(
        title=title,
        header_lines=header_lines,
        updated_as_on=updated_as_on,
        issued_on=issued_on,
        blocks=blocks[title_at + 1 :],
        footnotes=footnotes,
        warnings=warnings,
    )

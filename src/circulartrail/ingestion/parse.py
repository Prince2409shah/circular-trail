"""One call from saved file to ParsedDocument."""

import hashlib
from pathlib import Path

from circulartrail.ingestion.html_rbi import read_page
from circulartrail.ingestion.models import ParsedDocument
from circulartrail.ingestion.segment import segment


def parse_html(html: bytes, doc_key: str) -> ParsedDocument:
    return segment(read_page(html), doc_key, hashlib.sha256(html).hexdigest())


def parse_file(path: Path, doc_key: str) -> ParsedDocument:
    return parse_html(path.read_bytes(), doc_key)

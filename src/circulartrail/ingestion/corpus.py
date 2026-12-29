"""Read the hand-kept corpus files: corpus/manifest.csv and corpus/documents.csv.

manifest.csv  one row per saved file: where it came from and its sha256 (ADR-006).
documents.csv one row per saved file: which instrument it belongs to and its role.
  role=current   the instrument's latest consolidated text; its paragraphs define provisions
  role=snapshot  an older consolidated text; parsed and recorded, its wording becomes
                 versions in Phase 1.4, but it does not create provisions
  replaces       (optional) instrument_key of an older instrument this one restates; its
                 clauses are mapped to the old ones with EQUIVALENT_TO links
"""

import csv
import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast

Role = Literal["current", "snapshot"]


@dataclass(frozen=True)
class CorpusEntry:
    doc_key: str
    source_url: str
    saved_as: Path
    retrieved_on: date
    sha256: str
    instrument_key: str
    regulator: str
    instrument_type: str
    role: Role
    replaces: str | None = None


class CorpusError(ValueError):
    pass


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_corpus(root: Path) -> dict[str, CorpusEntry]:
    """Join the two CSVs on doc_key. Paths in saved_as are relative to the repo root."""
    with (root / "corpus" / "manifest.csv").open(encoding="utf-8", newline="") as fh:
        manifest = {row["doc_key"]: row for row in csv.DictReader(fh)}
    with (root / "corpus" / "documents.csv").open(encoding="utf-8", newline="") as fh:
        documents = {row["doc_key"]: row for row in csv.DictReader(fh)}

    missing = sorted(set(manifest) ^ set(documents))
    if missing:
        raise CorpusError(f"doc_keys in only one of manifest.csv/documents.csv: {missing}")

    entries: dict[str, CorpusEntry] = {}
    for key, m in manifest.items():
        d = documents[key]
        role = d["role"].strip()
        if role not in ("current", "snapshot"):
            raise CorpusError(f"{key}: role must be current or snapshot, got {role!r}")
        entries[key] = CorpusEntry(
            doc_key=key,
            source_url=m["source_url"].strip(),
            saved_as=root / m["saved_as"].strip(),
            retrieved_on=date.fromisoformat(m["retrieved_on"].strip()),
            sha256=m["sha256"].strip().lower(),
            instrument_key=d["instrument_key"].strip(),
            regulator=d["regulator"].strip(),
            instrument_type=d["instrument_type"].strip(),
            role=cast(Role, role),  # checked just above
            replaces=(d.get("replaces") or "").strip() or None,
        )
    return entries


def verify_file(entry: CorpusEntry) -> None:
    """The bytes on disk must be the bytes the manifest recorded."""
    if not entry.saved_as.exists():
        raise CorpusError(f"{entry.doc_key}: file not found: {entry.saved_as}")
    actual = sha256_of(entry.saved_as)
    if actual != entry.sha256:
        raise CorpusError(
            f"{entry.doc_key}: sha256 mismatch (manifest {entry.sha256[:12]}..., "
            f"file {actual[:12]}...). Re-save under a new doc_key instead of overwriting."
        )

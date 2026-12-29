"""Everything the endpoints need, made once when the server starts (Phase 7.1).

The endpoints know this class only, so a test can hand them a small stand-in.
"""

import threading
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from circulartrail.answering.cli import LOG, RESULTS, make_pipeline, make_retriever
from circulartrail.answering.pipeline import Answer, Options, Pipeline
from circulartrail.api import traces
from circulartrail.config import Settings
from circulartrail.graph.compare import Comparison, compare
from circulartrail.graph.trail import ClauseTrail, TrailReader
from circulartrail.retrieval.cli import collection_name
from circulartrail.retrieval.client import make_client
from circulartrail.retrieval.search import Hit
from circulartrail.storage.db import make_engine, make_session_factory


class Service:
    def __init__(self, settings: Settings, root: Path) -> None:
        self._settings = settings
        self._root = root
        self._engine: Engine = make_engine(settings)
        sessions: sessionmaker[Session] = make_session_factory(self._engine)
        self._reader = TrailReader(sessions)
        self._qdrant = make_client(settings)
        self._retriever = make_retriever(settings, self._qdrant)
        self._pipeline: Pipeline | None = None
        self._made_on: date | None = None
        # The models use every processor core, so two answers at once would only slow each other.
        self._one_at_a_time = threading.Lock()

    def ask(self, question: str, today: date, as_of: date | None) -> Iterator[str | Answer]:
        """The lock is held for one step, never while we wait for the visitor: whoever closes the
        page in the middle leaves this generator unfinished, and would keep the lock (C7.1)."""
        with self._one_at_a_time:
            steps = self._pipeline_of(today).stream(question, today, as_of)
        while True:
            with self._one_at_a_time:
                step = next(steps, None)
            if step is None:
                return
            if isinstance(step, Answer):
                traces.write(self._root / LOG, step)
            yield step

    def _pipeline_of(self, today: date) -> Pipeline:
        """Made late: without a key, everything else still works. Made again each day, because
        the limits on model calls and money count from when the pipeline was made."""
        if self._pipeline is None or self._made_on != today:
            self._pipeline = make_pipeline(
                self._settings, self._root, Options(), retriever=self._retriever
            )
            self._made_on = today
        return self._pipeline

    def search(self, question: str, as_of: date, limit: int) -> list[Hit]:
        """No language model: works without a key and when the daily limit is used up."""
        with self._one_at_a_time:
            return self._retriever.search(
                question, as_of, limit=limit, follow_links=True, rerank_for=question
            )

    def trail(self, key: str, path: str, as_of: date) -> ClauseTrail:
        return self._reader.trail(key, path, as_of)

    def compare(self, key: str, path: str, start: date, end: date) -> Comparison:
        return compare(self._reader, key, path, start, end)

    def usage(self) -> traces.Usage:
        return traces.summarise(traces.read(self._root / LOG))

    def reports(self) -> list[tuple[str, str]]:
        """The saved evaluation reports, as they were written by the evaluation commands."""
        folder = self._root / RESULTS
        return [
            (f.relative_to(folder).with_suffix("").as_posix(), f.read_text(encoding="utf-8"))
            for f in sorted(folder.rglob("*.md"))
        ]

    def health(self) -> tuple[bool, bool, bool]:
        """(database, search index, key is set)"""
        return self._database_works(), self._index_exists(), bool(self._settings.gemini_api_key)

    def _database_works(self) -> bool:
        try:
            with self._engine.connect() as c:
                c.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    def _index_exists(self) -> bool:
        try:
            return self._qdrant.collection_exists(collection_name(self._settings, True))
        except Exception:
            return False

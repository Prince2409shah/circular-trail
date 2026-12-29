"""Rerank: a slower, more careful second look at the best search hits (Phase 5.4).

The embedding model turns question and clause into numbers separately, so it never sees them
together. A cross-encoder reads both at once and gives one score. That is too slow for 1,500
clauses, but fine for the best 20.
"""

from collections.abc import Sequence
from typing import Protocol


class Reranker(Protocol):
    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        """One number per text; higher fits better. Comparable only within one query."""
        ...


class FastReranker:
    """A small cross-encoder through fastembed (ONNX Runtime): CPU only, no API cost."""

    def __init__(self, model_name: str, cache_dir: str) -> None:
        # Imported here because loading ONNX Runtime is slow and most commands don't need it.
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name, cache_dir=cache_dir)

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        return list(self._model.rerank(query, list(texts), batch_size=8))

"""Dense embeddings (Phase 2.4): text -> 384 numbers whose direction captures meaning.

The rest of the code depends on the small `Embedder` protocol, not on a library. Tests use a
fake, and Phase 5 can plug in a fine-tuned model without touching search.
"""

from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    @property
    def dim(self) -> int: ...

    def documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def query(self, text: str) -> list[float]: ...


class FastEmbedder:
    """BGE small through fastembed (ONNX Runtime): CPU only, no PyTorch, no API cost."""

    # BGE v1.5 was trained with this instruction on short queries, never on documents.
    # fastembed does not add it for us.
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str, cache_dir: str) -> None:
        # Imported here because loading ONNX Runtime is slow and most commands don't need it.
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name, cache_dir=cache_dir)
        self._dim = len(self.query("probe"))

    @property
    def dim(self) -> int:
        return self._dim

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        # Small batches keep memory low: a batch is padded to its longest text.
        return [v.tolist() for v in self._model.embed(list(texts), batch_size=16)]

    def query(self, text: str) -> list[float]:
        vector: list[float] = next(iter(self._model.embed([self.QUERY_PREFIX + text]))).tolist()
        return vector

"""Natural language inference: does a claim follow from a text? (Phase 6.2)

A model of this kind reads two texts and gives three chances that add up to 1: the first text
proves the second (entailment), rules it out (contradiction), or leaves it open (neutral).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

MAX_TOKENS = 512


@dataclass(frozen=True)
class Inference:
    proves: float
    rules_out: float


class Entailment(Protocol):
    def infer(self, text: str, claims: Sequence[str]) -> list[Inference]:
        """One result per claim."""
        ...


class OnnxEntailment:
    """A small model on the CPU: no API cost, and no text leaves the machine."""

    def __init__(self, repo: str, cache_dir: str, file: str = "onnx/model_quantized.onnx") -> None:
        # Imported here because loading ONNX Runtime is slow and most commands don't need it.
        import json
        from pathlib import Path

        import onnxruntime  # type: ignore[import-untyped, unused-ignore]
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        def get(name: str) -> str:
            return str(hf_hub_download(repo, name, cache_dir=cache_dir))

        config = json.loads(Path(get("config.json")).read_text(encoding="utf-8"))
        labels = {name.lower(): int(i) for i, name in config["id2label"].items()}
        self._proves, self._rules_out = labels["entailment"], labels["contradiction"]
        self._session: Any = onnxruntime.InferenceSession(
            get(file), providers=["CPUExecutionProvider"]
        )
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._tokenizer = Tokenizer.from_file(get("tokenizer.json"))
        # A clause stands at the end of its context, so a text that is too long loses its start.
        self._tokenizer.enable_truncation(MAX_TOKENS, strategy="only_first", direction="left")
        self._tokenizer.no_padding()

    def infer(self, text: str, claims: Sequence[str]) -> list[Inference]:
        return [self._one(text, claim) for claim in claims]

    def _one(self, text: str, claim: str) -> Inference:
        enc = self._tokenizer.encode(text, claim)
        feed = {
            "input_ids": enc.ids,
            "attention_mask": enc.attention_mask,
            "token_type_ids": enc.type_ids,
        }
        arrays = {k: np.array([v], dtype=np.int64) for k, v in feed.items() if k in self._inputs}
        chances = softmax(self._session.run(None, arrays)[0][0])
        return Inference(chances[self._proves], chances[self._rules_out])


def softmax(logits: Sequence[float]) -> list[float]:
    """Turn any numbers into chances that add up to 1."""
    x = np.asarray(logits, dtype=np.float64)
    e = np.exp(x - x.max())
    return [float(v) for v in e / e.sum()]

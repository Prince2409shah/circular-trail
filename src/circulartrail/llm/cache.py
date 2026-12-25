"""Saves replies on disk, so the same question is never paid for or waited for twice (Phase 3.1).

It also makes evaluations repeatable: the model itself may word the same answer differently.
"""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ValidationError

from circulartrail.llm.client import LLM, Reply, Usage


class CachedLLM:
    def __init__(self, inner: LLM, model: str, folder: Path) -> None:
        self._inner = inner
        self._model = model
        self._folder = folder

    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        path = self._folder / f"{self._key(system, prompt, schema)}.json"
        saved = self._read(path, schema)
        if saved:
            return saved
        reply = self._inner.ask(system, prompt, schema)
        self._write(path, reply)
        return reply

    def _key(self, system: str, prompt: str, schema: type[BaseModel]) -> str:
        """Everything that can change the reply is part of the key."""
        parts = [self._model, system, prompt, schema.model_json_schema()]
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()

    def _read[T: BaseModel](self, path: Path, schema: type[T]) -> Reply[T] | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return Reply(
                value=schema.model_validate(data["value"]),
                usage=Usage(**data["usage"]),
                cost_usd=0.0,
                seconds=data["seconds"],
                cached=True,
            )
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, KeyError, TypeError, ValidationError):
            return None  # a damaged file is treated as missing and written again

    def _write(self, path: Path, reply: Reply[BaseModel]) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        data = {
            "value": reply.value.model_dump(mode="json"),
            "seconds": round(reply.seconds, 3),
            "usage": {
                "input_tokens": reply.usage.input_tokens,
                "output_tokens": reply.usage.output_tokens,
            },
        }
        # Write aside, then rename: a crash cannot leave a half-written reply under the real name.
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(path)

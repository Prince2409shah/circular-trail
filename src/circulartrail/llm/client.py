"""What the rest of the code knows about a language model (Phase 3.1).

The pipeline depends on the `LLM` protocol only. Gemini, a cached model and a test fake all fit
it, so changing the provider means writing one class.
"""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


class LLMError(RuntimeError):
    """The model gave no usable reply. The message says why."""


class BadReplyError(LLMError):
    """The model answered, but not usably. Only this question is affected; others may work."""


class BudgetError(LLMError):
    """A call was refused before it was sent, because it could pass a limit."""


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int  # includes the model's hidden "thinking", which is billed as output


@dataclass(frozen=True)
class Reply[T: BaseModel]:
    value: T  # already checked against the schema
    usage: Usage
    cost_usd: float  # 0.0 on the free tier and for saved replies
    seconds: float  # how long the model took when it was really asked
    cached: bool = False


class LLM(Protocol):
    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        """Send one question and return a reply in the shape of `schema`, or raise LLMError."""
        ...

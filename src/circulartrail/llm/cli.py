"""Check that the LLM key works, with one tiny call.

uv run python -m circulartrail.llm.cli
"""

import sys
from pathlib import Path

from pydantic import BaseModel

from circulartrail.config import Settings, get_settings
from circulartrail.llm.budget import Budget
from circulartrail.llm.cache import CachedLLM
from circulartrail.llm.client import LLM, LLMError
from circulartrail.llm.gemini import GeminiLLM


class Check(BaseModel):
    capital: str


def make_llm(settings: Settings, pause: float = 0.0) -> LLM:
    """The model used by the pipeline: Gemini, behind the budget and the saved replies."""
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if not key:
        raise LLMError("CT_GEMINI_API_KEY is empty: add your key to .env")
    budget = Budget(
        settings.llm_model,
        settings.allow_paid_llm_calls,
        settings.max_usd_per_run,
        settings.max_llm_calls_per_run,
    )
    gemini = GeminiLLM(key, settings.llm_model, budget, pause=pause)
    return CachedLLM(gemini, settings.llm_model, Path(settings.llm_cache_dir))


def main() -> int:
    settings = get_settings()
    try:
        reply = make_llm(settings).ask("Answer in JSON.", "What is the capital of India?", Check)
    except LLMError as e:
        print(f"Not working: {e}")
        return 1
    print(f"{settings.llm_model} answered: {reply.value.capital}")
    print(
        f"{reply.usage.input_tokens} tokens in, {reply.usage.output_tokens} out, "
        f"{reply.seconds:.1f} s, ${reply.cost_usd:.4f}, saved reply: {reply.cached}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

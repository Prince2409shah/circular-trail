"""Gemini behind the `LLM` protocol, through Google's Interactions API (Phase 3.1)."""

import time

from google import genai
from google.genai import types

# The library has no public name for this error yet, so a new version could move it.
# test_gives_up_after_the_last_attempt would fail if that happens.
from google.genai._interactions import APIError
from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from circulartrail.llm.budget import Budget
from circulartrail.llm.client import LLMError, Reply, Usage

MAX_OUTPUT_TOKENS = 4096  # answers are short; this also caps the cost of a runaway reply


class GeminiLLM:
    def __init__(
        self, api_key: str, model: str, budget: Budget, http: types.HttpOptions | None = None
    ) -> None:
        self._model = model
        self._budget = budget
        self._client = genai.Client(
            api_key=api_key,
            http_options=http
            or types.HttpOptions(
                timeout=60_000,  # milliseconds
                # Waits longer after each failure. Covers "too many requests" and server errors.
                retry_options=types.HttpRetryOptions(attempts=4, initial_delay=2.0),
            ),
        )

    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        self._budget.before_call(system + prompt, MAX_OUTPUT_TOKENS)
        start = time.perf_counter()
        try:
            # No temperature: Gemini 3.5 ignores it, so equal prompts can get different replies.
            result = self._client.interactions.create(
                model=self._model,
                system_instruction=system,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema.model_json_schema(),
                },
                generation_config={"max_output_tokens": MAX_OUTPUT_TOKENS},
                store=False,  # do not keep our prompts on Google's side for later calls
            )
        except APIError as e:
            raise LLMError(f"Gemini call failed: {e}") from e
        seconds = time.perf_counter() - start
        if not isinstance(result, Interaction):  # a stream, which we never ask for
            raise LLMError("Gemini sent an unexpected kind of reply")

        used = result.usage
        usage = Usage(
            input_tokens=(used.total_input_tokens or 0) if used else 0,
            output_tokens=((used.total_output_tokens or 0) + (used.total_thought_tokens or 0))
            if used
            else 0,
        )
        # Recorded before the checks below, because a useless reply is billed as well.
        cost = self._budget.after_call(usage)

        if result.status != "completed" or not result.output_text:
            raise LLMError(f"Gemini returned no complete reply (status: {result.status})")
        try:
            value = schema.model_validate_json(result.output_text)
        except ValidationError as e:
            raise LLMError(f"Gemini's reply does not fit {schema.__name__}: {e}") from e
        return Reply(value, usage, cost, seconds)

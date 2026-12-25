"""Gemini behind the `LLM` protocol, through Google's Interactions API (Phase 3.1)."""

import queue
import threading
import time
from collections.abc import Callable
from typing import cast

from google import genai
from google.genai import types

# The library has no public name for this error yet, so a new version could move it.
# test_gives_up_after_the_last_attempt would fail if that happens.
from google.genai._interactions import APIError, RateLimitError
from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from circulartrail.llm.budget import Budget
from circulartrail.llm.client import BadReplyError, LLMError, Reply, Usage

MAX_OUTPUT_TOKENS = 4096  # answers are short; this also caps the cost of a runaway reply
DEADLINE = 180.0  # seconds for one question to the model, all retries together


MAX_WAIT = 60.0  # seconds; Google asks for more than this only when a daily limit is reached
SERVER_ERRORS = [408, 500, 502, 503, 504]  # tried again by the library; 429 by us, see below


def _asked_to_wait(error: RateLimitError) -> float | None:
    """Seconds from the Retry-After header, or None if it is missing or not a number."""
    try:
        return float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _in_words(seconds: float) -> str:
    return f"{seconds / 3600:.1f} hours" if seconds >= 3600 else f"{seconds / 60:.0f} minutes"


def within[T](seconds: float, call: Callable[[], T]) -> T:
    """Run `call`, but give up after `seconds`.

    The library's own timeout limits the wait for the NEXT bytes, so a connection that sends a
    byte now and then can hang for ever. A thread cannot be stopped in Python: it is left
    behind, and as a daemon it does not keep the program alive.
    """
    outcome: queue.Queue[tuple[T | None, BaseException | None]] = queue.Queue()

    def work() -> None:
        try:
            outcome.put((call(), None))
        except BaseException as e:
            outcome.put((None, e))

    threading.Thread(target=work, daemon=True).start()
    try:
        value, error = outcome.get(timeout=seconds)
    except queue.Empty:
        raise LLMError(f"Gemini gave no complete reply within {seconds:g} s") from None
    if error:
        raise error
    return cast(T, value)


class GeminiLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        budget: Budget,
        http: types.HttpOptions | None = None,
        pause: float = 0.0,
        deadline: float = DEADLINE,
    ) -> None:
        """`pause`: seconds between two calls, for long runs under a calls-per-minute limit."""
        self._model = model
        self._budget = budget
        self._pause = pause
        self._deadline = deadline
        self._last_call = float("-inf")
        http = http or types.HttpOptions(
            timeout=60_000,  # milliseconds
            retry_options=types.HttpRetryOptions(attempts=4, initial_delay=2.0),
        )
        retry = http.retry_options or types.HttpRetryOptions()
        self._attempts = retry.attempts or 1
        self._delay = retry.initial_delay or 1.0
        only_server_errors = retry.model_copy(update={"http_status_codes": SERVER_ERRORS})
        self._client = genai.Client(
            api_key=api_key,
            http_options=http.model_copy(update={"retry_options": only_server_errors}),
        )

    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        self._budget.before_call(system + prompt, MAX_OUTPUT_TOKENS)
        time.sleep(max(0.0, self._last_call + self._pause - time.perf_counter()))
        start = self._last_call = time.perf_counter()
        try:
            # No temperature: Gemini 3.5 ignores it, so equal prompts can get different replies.
            result = within(
                self._deadline,
                lambda: self._patiently(
                    lambda: self._client.interactions.create(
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
                ),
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
            raise BadReplyError(f"Gemini returned no complete reply (status: {result.status})")
        try:
            value = schema.model_validate_json(result.output_text)
        except ValidationError as e:
            raise BadReplyError(f"Gemini's reply does not fit {schema.__name__}: {e}") from e
        return Reply(value, usage, cost, seconds)

    def _patiently[T](self, call: Callable[[], T]) -> T:
        """Try again after "too many requests" (429), unless the limit is one for the whole day.

        The library would sleep for as long as Google asks, even for 20 hours, and our deadline
        would then report a slow reply instead of the real reason (challenge C5.1).
        """
        for attempt in range(1, self._attempts + 1):
            try:
                return call()
            except RateLimitError as e:
                wait = _asked_to_wait(e)
                if wait is not None and wait > MAX_WAIT:
                    raise LLMError(
                        f"the limit of {self._model} is used up; Google says to try again in "
                        f"{_in_words(wait)}: {e}"
                    ) from e
                if attempt == self._attempts:
                    raise
                time.sleep(self._delay * 2 ** (attempt - 1) if wait is None else wait)
        raise AssertionError("unreachable: attempts is at least 1")

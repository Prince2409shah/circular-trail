"""Stops LLM calls before they can cost too much (Phase 3.1)."""

from circulartrail.llm.client import BudgetError, Usage

# USD per 1M tokens (input, output), paid tier. From ai.google.dev, checked 2026-12-25.
PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
}


def list_price(model: str, usage: Usage) -> float:
    """What these tokens cost on the paid tier."""
    if model not in PRICES:
        raise BudgetError(f"no price known for {model}: add it to PRICES first")
    price_in, price_out = PRICES[model]
    return (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000


class Budget:
    """Limits for one run of the program.

    The number of calls is always limited, so a loop that never ends cannot use up the quota.
    Money is limited only when paid calls are allowed. We cannot see from here whether a key
    belongs to a project with billing: `allow_paid=False` relies on using a key without it.
    """

    def __init__(self, model: str, allow_paid: bool, max_usd: float, max_calls: int) -> None:
        self._model = model
        self._allow_paid = allow_paid
        self._max_usd = max_usd
        self._max_calls = max_calls
        self.calls = 0
        self.spent_usd = 0.0

    def before_call(self, text: str, max_output_tokens: int) -> None:
        """Refuse the call if its worst case would pass a limit."""
        if self.calls >= self._max_calls:
            raise BudgetError(f"limit of {self._max_calls} LLM calls per run reached")
        if self._allow_paid:
            # A token is at least one byte, so the byte count can only overestimate.
            worst = list_price(self._model, Usage(len(text.encode()), max_output_tokens))
            if self.spent_usd + worst > self._max_usd:
                raise BudgetError(
                    f"this call could cost ${worst:.4f}; ${self.spent_usd:.4f} of "
                    f"${self._max_usd:.2f} is already spent"
                )
        self.calls += 1

    def after_call(self, usage: Usage) -> float:
        """Record what the call really used and return its cost."""
        cost = list_price(self._model, usage) if self._allow_paid else 0.0
        self.spent_usd += cost
        return cost

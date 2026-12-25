"""Phase 3.1: the LLM client, tested without any real model.

Gemini's client talks to a tiny web server on this computer that plays Google's part.
"""

import json
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from google.genai import types
from pydantic import BaseModel

from circulartrail.config import Settings
from circulartrail.llm.budget import Budget, list_price
from circulartrail.llm.cache import CachedLLM
from circulartrail.llm.cli import make_llm
from circulartrail.llm.client import BudgetError, LLMError, Reply, Usage
from circulartrail.llm.gemini import GeminiLLM

MODEL = "gemini-3.5-flash-lite"


class Answer(BaseModel):
    text: str


class OtherAnswer(BaseModel):
    text: str
    sure: bool = True


class FakeGoogle:
    """Replies with `output`; answers 429 (too many requests) for the first `failures` calls."""

    def __init__(self) -> None:
        self.output = '{"text": "five years"}'
        self.status = "completed"
        self.failures = 0
        self.retry_after: str | None = None
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(json.loads(body))
                code, reply = fake.reply()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                if code == 429 and fake.retry_after:
                    self.send_header("Retry-After", fake.retry_after)
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

            def log_message(self, *args: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def reply(self) -> tuple[int, dict[str, Any]]:
        if self.failures > 0:
            self.failures -= 1
            return 429, {"error": {"code": 429, "message": "quota", "status": "EXHAUSTED"}}
        text = {"type": "text", "text": self.output}
        return 200, {
            "id": "1",
            "status": self.status,
            "steps": [{"type": "model_output", "content": [text]}],
            "usage": {
                "total_input_tokens": 100,
                "total_output_tokens": 20,
                "total_thought_tokens": 5,
            },
        }


@pytest.fixture
def google() -> Iterator[FakeGoogle]:
    fake = FakeGoogle()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def free(max_calls: int = 10) -> Budget:
    return Budget(MODEL, allow_paid=False, max_usd=0.0, max_calls=max_calls)


def local(google: FakeGoogle) -> types.HttpOptions:
    return types.HttpOptions(
        base_url=f"http://127.0.0.1:{google.server.server_port}",
        timeout=5000,
        retry_options=types.HttpRetryOptions(attempts=3, initial_delay=0.01),
    )


def gemini(google: FakeGoogle, budget: Budget) -> GeminiLLM:
    return GeminiLLM("test-key", MODEL, budget, local(google))


def test_reply_is_checked_and_counted(google: FakeGoogle) -> None:
    reply = gemini(google, free()).ask("Be short.", "How long?", Answer)
    assert reply.value == Answer(text="five years")
    assert reply.usage == Usage(100, 25)  # thinking tokens count as output
    assert reply.cost_usd == 0.0
    sent = google.requests[0]
    assert (sent["system_instruction"], sent["input"]) == ("Be short.", "How long?")
    assert sent["response_format"]["schema"] == Answer.model_json_schema()
    assert sent["store"] is False


def test_pause_keeps_calls_apart(google: FakeGoogle) -> None:
    llm = GeminiLLM("test-key", MODEL, free(), local(google), pause=1.0)
    begin = time.perf_counter()
    llm.ask("", "q", Answer)
    assert time.perf_counter() - begin < 1.0  # the first call does not wait
    llm.ask("", "q", Answer)
    assert time.perf_counter() - begin >= 1.0


def test_reply_that_trickles_in_for_ever_is_given_up() -> None:
    """One way to hang that the library's timeout does not stop (challenge C3.2)."""
    done = threading.Event()
    server = socket.create_server(("127.0.0.1", 0))

    def trickle() -> None:
        connection, _ = server.accept()
        connection.recv(65536)
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
        while not done.wait(0.05):
            connection.sendall(b" ")
        connection.close()

    threading.Thread(target=trickle, daemon=True).start()
    options = types.HttpOptions(base_url=f"http://127.0.0.1:{server.getsockname()[1]}", timeout=200)
    try:
        with pytest.raises(LLMError, match=r"within 0\.6 s"):
            GeminiLLM("test-key", MODEL, free(), options, deadline=0.6).ask("", "q", Answer)
    finally:
        done.set()
        server.close()


def test_too_many_requests_is_tried_again(google: FakeGoogle) -> None:
    google.failures = 2
    assert gemini(google, free()).ask("", "q", Answer).value.text == "five years"
    assert len(google.requests) == 3


def test_gives_up_after_the_last_attempt(google: FakeGoogle) -> None:
    google.failures = 99
    with pytest.raises(LLMError, match="429"):
        gemini(google, free()).ask("", "q", Answer)
    assert len(google.requests) == 3


def test_daily_limit_is_reported_at_once(google: FakeGoogle) -> None:
    """The library alone would sleep for 20 hours (challenge C5.1)."""
    google.failures = 99
    google.retry_after = "74970"
    begin = time.perf_counter()
    with pytest.raises(LLMError, match=r"used up.*20\.8 hours"):
        gemini(google, free()).ask("", "q", Answer)
    assert time.perf_counter() - begin < 5
    assert len(google.requests) == 1


def test_a_short_wait_is_respected(google: FakeGoogle) -> None:
    google.failures = 1
    google.retry_after = "1"
    begin = time.perf_counter()
    assert gemini(google, free()).ask("", "q", Answer).value.text == "five years"
    assert time.perf_counter() - begin >= 1.0


@pytest.mark.parametrize(
    ("status", "output", "message"),
    [
        ("completed", '{"wrong": 1}', "does not fit Answer"),
        ("completed", "not json", "does not fit Answer"),
        ("incomplete", '{"text": "cut o', "incomplete"),
    ],
)
def test_unusable_reply_is_an_error_but_still_billed(
    google: FakeGoogle, status: str, output: str, message: str
) -> None:
    google.status, google.output = status, output
    budget = Budget(MODEL, allow_paid=True, max_usd=1.0, max_calls=10)
    with pytest.raises(LLMError, match=message):
        gemini(google, budget).ask("", "q", Answer)
    assert budget.spent_usd == pytest.approx((100 * 0.30 + 25 * 2.50) / 1e6)


def test_call_limit_stops_before_sending(google: FakeGoogle) -> None:
    llm = gemini(google, free(max_calls=1))
    llm.ask("", "q", Answer)
    with pytest.raises(BudgetError, match="limit of 1"):
        llm.ask("", "q", Answer)
    assert len(google.requests) == 1


def test_paid_call_that_could_pass_the_cap_is_never_sent(google: FakeGoogle) -> None:
    # 4,096 output tokens could cost about one cent, more than the cap.
    llm = gemini(google, Budget(MODEL, allow_paid=True, max_usd=0.005, max_calls=10))
    with pytest.raises(BudgetError, match="could cost"):
        llm.ask("", "q", Answer)
    assert google.requests == []


def test_price_of_a_million_tokens_and_of_an_unknown_model() -> None:
    assert list_price(MODEL, Usage(1_000_000, 1_000_000)) == pytest.approx(2.80)
    with pytest.raises(BudgetError, match="no price"):
        list_price("other-model", Usage(1, 1))


class CountingLLM:
    def __init__(self) -> None:
        self.calls = 0

    def ask[T: BaseModel](self, system: str, prompt: str, schema: type[T]) -> Reply[T]:
        self.calls += 1
        return Reply(
            schema.model_validate({"text": f"₹50,000 #{self.calls}"}), Usage(9, 3), 0.1, 2.0
        )


def test_same_question_is_answered_from_disk(tmp_path: Path) -> None:
    inner = CountingLLM()
    first = CachedLLM(inner, MODEL, tmp_path).ask("s", "q", Answer)
    second = CachedLLM(inner, MODEL, tmp_path).ask("s", "q", Answer)  # as after a restart
    assert inner.calls == 1
    assert second.value == first.value
    assert (first.cached, second.cached, second.cost_usd) == (False, True, 0.0)
    assert (second.usage, second.seconds) == (first.usage, first.seconds)


def test_any_change_of_the_input_asks_again(tmp_path: Path) -> None:
    inner = CountingLLM()
    llm = CachedLLM(inner, MODEL, tmp_path)
    llm.ask("s", "q", Answer)
    llm.ask("s2", "q", Answer)
    llm.ask("s", "q2", Answer)
    llm.ask("s", "q", OtherAnswer)
    CachedLLM(inner, "gemini-3.1-flash-lite", tmp_path).ask("s", "q", Answer)
    assert inner.calls == 5


def test_damaged_file_is_replaced(tmp_path: Path) -> None:
    inner = CountingLLM()
    llm = CachedLLM(inner, MODEL, tmp_path)
    llm.ask("s", "q", Answer)
    next(tmp_path.glob("*.json")).write_text("{half", encoding="utf-8")
    assert llm.ask("s", "q", Answer).cached is False
    assert llm.ask("s", "q", Answer).cached is True


def test_missing_key_gives_a_clear_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CT_GEMINI_API_KEY", "")
    with pytest.raises(LLMError, match="CT_GEMINI_API_KEY is empty"):
        make_llm(Settings(_env_file=None))

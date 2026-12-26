"""The real server process path: uvicorn, HTTP and server-sent events, with a slow stand-in."""

import http.client
import json
import threading
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
import uvicorn

from circulartrail.answering.pipeline import Answer
from circulartrail.api.app import create_app
from circulartrail.api.limits import RateLimiter
from circulartrail.api.service import Service
from circulartrail.config import Settings

pytestmark = pytest.mark.integration


class SlowPipeline:
    """Three steps of 0.3 s."""

    def stream(self, question: str, today: date, as_of: date | None) -> Iterator[str | Answer]:
        for name in ("understand", "retrieve", "write"):
            time.sleep(0.3)
            yield name
        yield Answer(question, "refused", today, "")


@pytest.fixture
def port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    monkeypatch.setattr("circulartrail.api.service.make_retriever", lambda settings: None)
    monkeypatch.setattr(
        "circulartrail.api.service.make_pipeline", lambda *args, **kwargs: SlowPipeline()
    )
    service = Service(Settings(), tmp_path)
    app = create_app(service, RateLimiter(100, 60.0), ["127.0.0.1"])
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(10)


def _ask(port: int) -> http.client.HTTPResponse:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = json.dumps({"question": "How long?"})
    connection.request("POST", "/api/ask", body, {"Content-Type": "application/json"})
    return connection.getresponse()


def _events(reply: http.client.HTTPResponse) -> Iterator[str]:
    for line in reply:
        if line.startswith(b"event:"):
            yield line[6:].strip().decode()


def test_each_step_arrives_when_it_is_done(port: int) -> None:
    start = time.monotonic()
    arrived = [(name, time.monotonic() - start) for name in _events(_ask(port))]
    assert [name for name, _ in arrived] == ["step", "step", "step", "answer"]
    assert arrived[-1][1] - arrived[0][1] > 0.4  # not all at once at the end


def test_a_visitor_who_leaves_does_not_block_the_next_one(port: int) -> None:
    reply = _ask(port)
    assert next(_events(reply)) == "step"
    reply.close()
    assert list(_events(_ask(port)))[-1] == "answer"


def test_health_against_the_real_database_and_index(port: int) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request("GET", "/api/health")
    assert json.loads(connection.getresponse().read())["database"] is True

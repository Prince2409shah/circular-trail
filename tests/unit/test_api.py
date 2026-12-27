"""Phase 7: the HTTP layer with a stand-in for the pipeline, the search and the database."""

import json
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from circulartrail.answering.pipeline import Answer, CitedClaim, Step
from circulartrail.api import schemas, traces
from circulartrail.api.app import create_app
from circulartrail.api.limits import RateLimiter
from circulartrail.graph.compare import Comparison, diff_words
from circulartrail.graph.trail import ClauseTrail
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.search import Hit
from circulartrail.storage.queries import ClauseChange, ClauseVersion, Counterpart

START, DAY = date(2016, 2, 25), date(2024, 1, 1)
CLAIM = CitedClaim("Ten percent.", "more than 10 percent", "md", "3(a)", START, None, "look")
ANSWER = Answer(
    question="Who is an owner?",
    status="answered",
    as_of=DAY,
    date_note="date given",
    claims=[CLAIM],
    dropped=["a wrong one"],
    steps=[Step("expand", 1.0, 100, 10), Step("write", 2.0, 900, 90)],
)
HIT = Hit("id", 1.0, "md", "3(a)", "own words", "all words", START, None)


def _trail(as_of: date, text: str) -> ClauseTrail:
    change = ClauseChange(
        "3(a)", date(2023, 4, 28), "amended", "c1", "Circular 1", "explicit", "Amended vide ..."
    )
    return ClauseTrail(
        "md",
        "3(a)",
        as_of,
        "in_force",
        ClauseVersion("md", "3(a)", None, text, START, None),
        (change,),
        (),
        (),
    )


class FakeBackend:
    def __init__(self, failure: Exception | None = None) -> None:
        self.failure = failure
        self.asked: list[tuple[str, date | None]] = []

    def ask(self, question: str, today: date, as_of: date | None) -> Iterator[str | Answer]:
        self.asked.append((question, as_of))
        yield "understand"
        if self.failure:
            raise self.failure
        yield "write"
        yield ANSWER

    def search(self, question: str, as_of: date, limit: int) -> list[Hit]:
        return [HIT] * limit

    def trail(self, key: str, path: str, as_of: date) -> ClauseTrail:
        if path != "3(a)":
            raise LookupError(f"{key} has no clause {path}")
        return _trail(as_of, "ten")

    def compare(self, key: str, path: str, start: date, end: date) -> Comparison:
        if start >= end:
            raise ValueError("the first date must be earlier")
        edits = diff_words("more than 25", "more than 10")
        old, new = _trail(start, "more than 25"), _trail(end, "more than 10")
        return Comparison(old, new, "changed", edits, old.changes)

    def usage(self) -> traces.Usage:
        return traces.summarise([])

    def reports(self) -> list[tuple[str, str]]:
        return [("retrieval/report", "# Report")]

    def health(self) -> tuple[bool, bool, bool]:
        return True, True, False


def client(backend: FakeBackend, allowed: int = 100, web: Path | None = None) -> TestClient:
    app = create_app(backend, RateLimiter(allowed, 60.0), ["localhost"], web)
    return TestClient(app, base_url="http://localhost")


def events(text: str) -> list[tuple[str, dict[str, object]]]:
    out = []
    for block in text.replace("\r\n", "\n").strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        out.append((fields["event"], json.loads(fields["data"])))
    return out


def test_ask_streams_the_steps_and_then_the_answer() -> None:
    backend = FakeBackend()
    body = {"question": "Who is an owner?", "as_of": "2024-01-01"}
    reply = client(backend).post("/api/ask", json=body)
    assert reply.headers["content-type"].startswith("text/event-stream")
    got = events(reply.text)
    assert [name for name, _ in got] == ["step", "step", "answer"]
    answer = got[-1][1]
    assert backend.asked == [("Who is an owner?", DAY)]
    assert (answer["status"], answer["removed"], answer["tokens"]) == ("answered", 1, 1100)
    claims = answer["claims"]
    assert isinstance(claims, list)
    [claim] = claims
    assert (claim["path"], claim["doubt"], claim["valid_to"]) == ("3(a)", "look", None)


def test_without_the_language_model_the_search_still_answers() -> None:
    backend = FakeBackend(LLMError("the limit is used up"))
    name, data = events(client(backend).post("/api/ask", json={"question": "abc"}).text)[-1]
    assert (name, data["message"]) == ("problem", "the limit is used up")
    assert len(data["hits"]) == 5  # type: ignore[arg-type]


def test_only_a_refusal_shows_the_closest_clauses() -> None:
    refused = replace(ANSWER, status="refused", claims=[], sources=[HIT] * 5)
    assert len(schemas.AnswerOut.of(refused).nearest) == 3
    assert schemas.AnswerOut.of(replace(ANSWER, sources=[HIT])).nearest == []


def test_an_unexpected_error_does_not_leak_details() -> None:
    backend = FakeBackend(RuntimeError("password=secret"))
    text = client(backend).post("/api/ask", json={"question": "abc"}).text
    assert events(text)[-1][0] == "problem"
    assert "secret" not in text


@pytest.mark.parametrize("question", ["", "ab", "x" * 501])
def test_bad_questions_never_reach_the_model(question: str) -> None:
    backend = FakeBackend()
    assert client(backend).post("/api/ask", json={"question": question}).status_code == 422
    assert not backend.asked


def test_too_many_questions_are_refused_with_the_time_to_wait() -> None:
    backend = FakeBackend()
    c = client(backend, allowed=2)
    codes = [c.post("/api/ask", json={"question": "abc"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert int(c.post("/api/ask", json={"question": "abc"}).headers["retry-after"]) > 0
    assert len(backend.asked) == 2
    assert c.get("/api/search", params={"q": "abc"}).status_code == 200  # costs no model call


def test_other_host_names_are_refused() -> None:
    reply = client(FakeBackend()).get("/api/health", headers={"host": "evil.example"})
    assert reply.status_code == 400


def test_the_page_learns_that_an_older_version_is_not_known() -> None:
    t = _trail(date(2026, 1, 1), "ten")
    assert not schemas.TrailOut.of(t).predecessor_unknown  # the first document of its line
    lost = replace(t, has_predecessor=True)
    assert schemas.TrailOut.of(lost).predecessor_unknown
    found = replace(lost, older=(Counterpart("old", "3(a)", 0.9),))
    assert not schemas.TrailOut.of(found).predecessor_unknown


def test_trail_and_compare() -> None:
    c = client(FakeBackend())
    where = {"instrument": "md", "path": "3(a)"}
    trail = c.get("/api/trail", params={**where, "as_of": "2024-01-01"}).json()
    assert (trail["text"], trail["changes"][0]["source_title"]) == ("ten", "Circular 1")
    assert c.get("/api/trail", params={**where, "path": "99"}).status_code == 404
    days = {"start": "2020-01-01", "end": "2024-01-01"}
    result = c.get("/api/compare", params={**where, **days}).json()
    assert [(e["kind"], e["text"]) for e in result["edits"]][1:] == [
        ("removed", "25"),
        ("added", "10"),
    ]
    wrong_order = {"start": "2024-01-01", "end": "2020-01-01"}
    assert c.get("/api/compare", params={**where, **wrong_order}).status_code == 422


def test_health_reports_and_the_web_page(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>CircularTrail</h1>", encoding="utf-8")
    c = client(FakeBackend(), web=tmp_path)
    health = c.get("/api/health").json()
    assert (health["ok"], health["language_model"]) == (True, False)
    assert c.get("/api/reports").json()[0]["name"] == "retrieval/report"
    assert "CircularTrail" in c.get("/").text


def test_the_window_moves_and_visitors_are_separate() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60.0, clock=lambda: now[0])
    assert limiter.wait("a") == 0
    now[0] = 30
    assert limiter.wait("a") == 0
    assert limiter.wait("a") == 30  # the first one leaves the window at 60
    assert limiter.wait("b") == 0
    now[0] = 60
    assert limiter.wait("a") == 0
    assert limiter.wait("a") == 30


def test_times_are_added_up_per_question_and_saved_replies_left_out(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    twice = [Step("write", 1.0, 5, 5, 0.5), Step("write", 3.0, 5, 5, 0.5)]
    for steps in (twice, [Step("write", 2.0, 5, 5)], [Step("write", 90.0, 5, 5, cached=True)]):
        traces.write(log, Answer("q", "refused", DAY, "", steps=steps))
    with log.open("a", encoding="utf-8") as fh:
        fh.write('{"cut off')
    usage = traces.summarise(traces.read(log))
    assert (usage.questions, usage.refused, usage.model_calls, usage.cost_usd) == (3, 3, 3, 1.0)
    assert [(s.stage, s.runs, s.p50, s.p95) for s in usage.stages] == [
        ("write", 2, 2.0, 4.0),
        ("total", 2, 2.0, 4.0),
    ]


def test_percentile_takes_the_nearest_rank() -> None:
    values = [float(i) for i in range(1, 21)]
    assert (traces.percentile(values, 0.5), traces.percentile(values, 0.95)) == (10.0, 19.0)
    assert traces.percentile([7.0], 0.95) == 7.0


def test_the_web_page_expects_the_fields_that_the_server_sends() -> None:
    source = (Path(__file__).parents[2] / "web/lib/types.ts").read_text(encoding="utf-8")
    web = {
        name: set(re.findall(r"^\s*(\w+):", body, re.M))
        for name, body in re.findall(r"^export type (\w+) = \{\n(.*?)^\};", source, re.M | re.S)
    }
    pairs: dict[str, type[BaseModel]] = {
        "Claim": schemas.ClaimOut,
        "Change": schemas.ChangeOut,
        "Trail": schemas.TrailOut,
        "Comparison": schemas.ComparisonOut,
        "Answer": schemas.AnswerOut,
        "Hit": schemas.HitOut,
    }
    for name, model in pairs.items():
        assert web[name] == set(model.model_fields), name

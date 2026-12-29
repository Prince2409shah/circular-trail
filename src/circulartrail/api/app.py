"""The HTTP endpoints (Phase 7.2).

uv run python -m circulartrail.api      # then open http://127.0.0.1:8000

POST /api/ask streams: "step" events while the pipeline works, then one "answer" or "problem".
Claims are not streamed word by word, because no claim may be shown before it was checked.
"""

import logging
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from circulartrail.answering.pipeline import Answer
from circulartrail.api.limits import RateLimiter
from circulartrail.api.login import LoginWall, Sessions
from circulartrail.api.schemas import (
    AnswerOut,
    AskRequest,
    ComparisonOut,
    HealthOut,
    HitOut,
    ProblemOut,
    ReportOut,
    SessionOut,
    StepOut,
    TrailOut,
)
from circulartrail.api.traces import Usage
from circulartrail.api.visitor import VisitorAddress
from circulartrail.graph.compare import Comparison
from circulartrail.graph.trail import ClauseTrail
from circulartrail.llm.client import LLMError
from circulartrail.retrieval.search import Hit

log = logging.getLogger(__name__)

LOGIN_ATTEMPTS, LOGIN_WINDOW = 5, 15 * 60.0  # per visitor
HITS_INSTEAD = 5  # clauses shown when the language model is not usable


class Backend(Protocol):
    """What the endpoints need. `Service` is the real one."""

    def ask(self, question: str, today: date, as_of: date | None) -> Iterator[str | Answer]: ...
    def search(self, question: str, as_of: date, limit: int) -> list[Hit]: ...
    def trail(self, key: str, path: str, as_of: date) -> ClauseTrail: ...
    def compare(self, key: str, path: str, start: date, end: date) -> Comparison: ...
    def usage(self) -> Usage: ...
    def reports(self) -> list[tuple[str, str]]: ...
    def health(self) -> tuple[bool, bool, bool]: ...


def create_app(
    backend: Backend,
    limiter: RateLimiter,
    hosts: list[str],
    web: Path | None = None,
    sessions: Sessions | None = None,
    https: bool = False,
    behind_proxy: bool = False,
) -> FastAPI:
    app = FastAPI(title="CircularTrail", description="Not legal advice.")
    # The middleware added last runs first: the name of the server, then the login, then the rest.
    if sessions:
        attempts = RateLimiter(LOGIN_ATTEMPTS, LOGIN_WINDOW)
        app.add_middleware(LoginWall, sessions=sessions, attempts=attempts, https=https)
    # Only the names we expect: otherwise a web site could point its own name at this server
    # and read the answers through the visitor's browser.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    if behind_proxy:
        app.add_middleware(VisitorAddress)

    def limited(request: Request) -> None:
        wait = limiter.wait(request.client.host if request.client else "unknown")
        if wait:
            seconds = str(int(wait) + 1)
            raise HTTPException(
                429, f"Too many questions. Try again in {seconds} s.", {"Retry-After": seconds}
            )

    @app.post("/api/ask", response_class=EventSourceResponse, dependencies=[Depends(limited)])
    def ask(body: AskRequest) -> Iterable[ServerSentEvent]:
        today = date.today()
        try:
            for step in backend.ask(body.question, today, body.as_of):
                if isinstance(step, Answer):
                    yield ServerSentEvent(event="answer", data=AnswerOut.of(step))
                else:
                    yield ServerSentEvent(event="step", data=StepOut(name=step))
        except LLMError as e:
            log.warning("language model not usable: %s", e)
            hits = backend.search(body.question, body.as_of or today, HITS_INSTEAD)
            problem = ProblemOut(message=str(e), hits=[HitOut.of(h) for h in hits])
            yield ServerSentEvent(event="problem", data=problem)
        except Exception:
            # The status 200 is already sent, so the page can only learn of it through an event.
            log.exception("question failed")
            broken = ProblemOut(message="Something went wrong on the server.", hits=[])
            yield ServerSentEvent(event="problem", data=broken)

    @app.get("/api/search")
    def search(
        q: Annotated[str, Query(min_length=3, max_length=500)],
        as_of: date | None = None,
        limit: Annotated[int, Query(ge=1, le=20)] = 10,
    ) -> list[HitOut]:
        return [HitOut.of(h) for h in backend.search(q, as_of or date.today(), limit)]

    # Paths such as "Annex I/(A)" hold slashes, so a clause is named by query parameters.
    @app.get("/api/trail")
    def trail(instrument: str, path: str, as_of: date | None = None) -> TrailOut:
        try:
            return TrailOut.of(backend.trail(instrument, path, as_of or date.today()))
        except LookupError as e:
            raise HTTPException(404, str(e)) from None

    @app.get("/api/compare")
    def compare(instrument: str, path: str, start: date, end: date) -> ComparisonOut:
        try:
            return ComparisonOut.of(backend.compare(instrument, path, start, end))
        except LookupError as e:
            raise HTTPException(404, str(e)) from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None

    @app.get("/api/session")
    def session() -> SessionOut:
        """Whether the page should offer "Log out"."""
        return SessionOut(login=sessions is not None)

    @app.get("/api/usage")
    def usage() -> Usage:
        return backend.usage()

    @app.get("/api/reports")
    def reports() -> list[ReportOut]:
        return [ReportOut(name=n, markdown=m) for n, m in backend.reports()]

    @app.get("/api/health")
    def health() -> HealthOut:
        database, index, key = backend.health()
        return HealthOut(
            ok=database and index, database=database, search_index=index, language_model=key
        )

    if web and web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True))
    return app

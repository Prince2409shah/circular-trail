"""One password in front of the whole server, for when it can be reached from the internet.

uv run python -m circulartrail.api.login     # type a password, get the line for .env

The password itself is never stored, only a scrypt hash of it. A right password starts a session:
a random token in a cookie that scripts on the page cannot read. The server keeps only the token's
hash, in memory, so a restart logs everybody out.
"""

import getpass
import hashlib
import hmac
import html
import secrets
import threading
import time
from collections.abc import Callable
from urllib.parse import parse_qs

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from circulartrail.api.limits import RateLimiter

COOKIE = "ct_session"
SESSION_SECONDS = 7 * 24 * 3600
SHORTEST = 12  # characters: long enough that guessing over the network is hopeless
LONGEST_FORM = 2_000  # bytes: a login form is tiny, so a bigger body is not read
_N, _R, _P = 2**15, 8, 1  # scrypt: about 32 MB of memory and a tenth of a second for each guess


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024, dklen=32
    )


def make_hash(password: str) -> str:
    """The value of CT_API_PASSWORD_HASH. No "$" in it: Docker Compose would read it as a name."""
    if len(password) < SHORTEST:
        raise ValueError(f"The password needs at least {SHORTEST} characters.")
    salt = secrets.token_bytes(16)
    return f"scrypt:{salt.hex()}:{_scrypt(password, salt).hex()}"


class Sessions:
    """Checks the password and remembers who is logged in."""

    def __init__(self, password_hash: str, clock: Callable[[], float] = time.time) -> None:
        kind, _, rest = password_hash.partition(":")
        salt, _, digest = rest.partition(":")
        if kind != "scrypt" or len(salt) != 32 or len(digest) != 64:
            raise ValueError("CT_API_PASSWORD_HASH is not a hash made by circulartrail.api.login")
        self._salt, self._digest = bytes.fromhex(salt), bytes.fromhex(digest)
        self._clock = clock
        self._ends: dict[str, float] = {}  # hash of the token -> when it stops working
        self._lock = threading.Lock()

    def log_in(self, password: str) -> str | None:
        """A new token, or None if the password is wrong."""
        # compare_digest takes the same time wherever the difference is.
        if not hmac.compare_digest(_scrypt(password, self._salt), self._digest):
            return None
        token, now = secrets.token_urlsafe(32), self._clock()
        with self._lock:
            self._ends = {t: end for t, end in self._ends.items() if end > now}
            self._ends[_name(token)] = now + SESSION_SECONDS
        return token

    def valid(self, token: str | None) -> bool:
        with self._lock:
            return bool(token) and self._ends.get(_name(token or ""), 0.0) > self._clock()

    def log_out(self, token: str | None) -> None:
        with self._lock:
            self._ends.pop(_name(token or ""), None)


def _name(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class LoginWall:
    """Lets nothing through without a session: no page, no API, no list of endpoints.

    A plain ASGI class. Starlette's BaseHTTPMiddleware can hold back streamed events.
    """

    def __init__(
        self, app: ASGIApp, sessions: Sessions, attempts: RateLimiter, https: bool
    ) -> None:
        self._app = app
        self._sessions = sessions
        self._attempts = attempts
        self._https = https

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":  # there are no web sockets here, so none may slip past
            raise RuntimeError(f"unexpected connection: {scope['type']}")
        request = Request(scope, receive)
        token = request.cookies.get(COOKIE)
        reply: Response
        if scope["path"] == "/login":
            reply = await self._login(request, token)
        elif not self._sessions.valid(token):
            reply = self._stop(request)
        elif scope["path"] == "/logout" and request.method == "POST":
            self._sessions.log_out(token)
            reply = RedirectResponse("/login", 303)
            reply.delete_cookie(COOKIE)
        else:
            await self._app(scope, receive, send)
            return
        reply.headers["Cache-Control"] = "no-store"
        await reply(scope, receive, send)

    def _stop(self, request: Request) -> Response:
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse("/login", 303)
        return JSONResponse({"detail": "Please log in first."}, 401)

    async def _login(self, request: Request, token: str | None) -> Response:
        if request.method in ("GET", "HEAD"):
            return RedirectResponse("/", 303) if self._sessions.valid(token) else _page()
        if request.method != "POST":
            return Response(status_code=405)
        # Counted before the hash is computed, because the hash is slow on purpose.
        wait = self._attempts.wait(request.client.host if request.client else "unknown")
        if wait:
            minutes = int(wait / 60) + 1
            page = _page(f"Too many attempts. Try again in {minutes} minutes.", 429)
            page.headers["Retry-After"] = str(int(wait) + 1)
            return page
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > LONGEST_FORM:
                return _page("That is too long.", 413)
        typed = parse_qs(body.decode(errors="replace")).get("password", [""])[0]
        new = await run_in_threadpool(self._sessions.log_in, typed)  # slow, others go on
        if new is None:
            return _page("That password is not right.", 401)
        reply = RedirectResponse("/", 303)
        reply.set_cookie(
            COOKIE, new, SESSION_SECONDS, httponly=True, samesite="lax", secure=self._https
        )
        return reply


def _page(problem: str = "", status: int = 200) -> HTMLResponse:
    # Complete in itself: the files of the real page are behind the wall too.
    note = f'<p role="alert">{html.escape(problem)}</p>' if problem else ""
    text = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Log in to CircularTrail</title><style>
:root{{color-scheme:light dark;--line:light-dark(#8a919e,#6b7484);
--blue:light-dark(#1d4fd8,#9ab8ff)}}
body{{margin:0;min-height:100dvh;display:grid;place-items:center;font:17px/1.5 system-ui,sans-serif;
background:light-dark(#fff,#0f1720);color:light-dark(#16202c,#e8edf4)}}
form{{width:min(320px,calc(100vw - 32px));display:grid;gap:12px}}h1{{font-size:28px;margin:0}}
p{{margin:0}}[role=alert]{{color:light-dark(#b42318,#ffa198)}}
input,button{{font:inherit;min-height:46px;border-radius:8px;box-sizing:border-box;width:100%}}
input{{border:1px solid var(--line);padding:0 12px;background:transparent;color:inherit}}
button{{border:0;background:var(--blue);color:light-dark(#fff,#0f1720);font-weight:600}}
:focus-visible{{outline:3px solid var(--blue);outline-offset:2px}}
</style></head><body><form method="post" action="/login"><h1>CircularTrail</h1>
<p>This site is private.</p><label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password"
 required autofocus>{note}<button>Log in</button></form></body></html>"""
    return HTMLResponse(text, status)


def main() -> None:
    first = getpass.getpass(f"New password (at least {SHORTEST} characters, not shown): ")
    if first != getpass.getpass("The same again: "):
        raise SystemExit("The two do not match. Nothing was made.")
    try:
        print(f"\nPut this line into .env:\nCT_API_PASSWORD_HASH={make_hash(first)}")
    except ValueError as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()

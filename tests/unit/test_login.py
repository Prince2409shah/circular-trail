"""Phase 8: the login in front of the server."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import FakeBackend

from circulartrail.api import __main__ as server
from circulartrail.api import login
from circulartrail.api.app import LOGIN_ATTEMPTS, create_app
from circulartrail.api.limits import RateLimiter
from circulartrail.api.login import COOKIE, SESSION_SECONDS, Sessions, make_hash
from circulartrail.config import Settings

PASSWORD = "correct horse battery"
HASH = make_hash(PASSWORD)
PAGE = {"accept": "text/html"}


def client(tmp_path: Path, https: bool = False) -> tuple[TestClient, FakeBackend]:
    (tmp_path / "index.html").write_text("the real page", encoding="utf-8")
    backend = FakeBackend()
    app = create_app(
        backend, RateLimiter(100, 60.0), ["localhost"], tmp_path, Sessions(HASH), https
    )
    base = "https://localhost" if https else "http://localhost"
    return TestClient(app, base_url=base, follow_redirects=False), backend


def test_nothing_is_open_without_a_login(tmp_path: Path) -> None:
    c, backend = client(tmp_path)
    paths = ("/api/search?q=abc", "/api/health", "/api/usage", "/openapi.json", "/index.html", "/x")
    for path in (*paths, "/login/", "//login", "/LOGIN"):
        reply = c.get(path)
        assert reply.status_code == 401, path
        assert "real page" not in reply.text
    assert c.post("/api/ask", json={"question": "Who is it?"}).status_code == 401
    assert c.post("/logout").status_code == 401
    assert not backend.asked
    page = c.get("/", headers=PAGE)
    assert (page.status_code, page.headers["location"]) == (303, "/login")


def test_the_right_password_opens_everything_until_logout(tmp_path: Path) -> None:
    c, backend = client(tmp_path)
    assert 'type="password"' in c.get("/login").text
    reply = c.post("/login", data={"password": PASSWORD})
    assert (reply.status_code, reply.headers["location"]) == (303, "/")
    assert "HttpOnly" in reply.headers["set-cookie"]
    assert "SameSite=lax" in reply.headers["set-cookie"]
    assert c.get("/", headers=PAGE).text == "the real page"
    assert c.get("/api/session").json() == {"login": True}
    assert "event: answer" in c.post("/api/ask", json={"question": "Who is it?"}).text
    assert len(backend.asked) == 1
    assert c.get("/login").headers["location"] == "/"

    token = c.cookies[COOKIE]
    assert c.post("/logout").headers["location"] == "/login"
    # The old token is dead on the server too, not only deleted in the browser.
    assert c.get("/api/health", headers={"cookie": f"{COOKIE}={token}"}).status_code == 401


def test_a_wrong_password_and_a_made_up_token_open_nothing(tmp_path: Path) -> None:
    c, _ = client(tmp_path)
    for typed in ("", "wrong", PASSWORD + " ", HASH):
        assert c.post("/login", data={"password": typed}).status_code in (401, 429)
    assert COOKIE not in c.cookies
    assert c.get("/api/health", headers={"cookie": f"{COOKIE}=made-up"}).status_code == 401
    assert c.get("/api/health", headers={"cookie": f"{COOKIE}="}).status_code == 401


def test_guessing_is_stopped_even_with_the_right_password(tmp_path: Path) -> None:
    c, _ = client(tmp_path)
    for _i in range(LOGIN_ATTEMPTS):
        assert c.post("/login", data={"password": "wrong"}).status_code == 401
    reply = c.post("/login", data={"password": PASSWORD})
    assert reply.status_code == 429
    assert int(reply.headers["Retry-After"]) > 60


def test_a_huge_form_is_not_read(tmp_path: Path) -> None:
    c, _ = client(tmp_path)
    assert c.post("/login", data={"password": "x" * 5_000}).status_code == 413


def test_behind_https_the_cookie_never_travels_without_it(tmp_path: Path) -> None:
    c, _ = client(tmp_path, https=True)
    assert "Secure" in c.post("/login", data={"password": PASSWORD}).headers["set-cookie"]


def test_a_session_ends() -> None:
    now = [1000.0]
    sessions = Sessions(HASH, clock=lambda: now[0])
    token = sessions.log_in(PASSWORD)
    assert sessions.valid(token)
    now[0] += SESSION_SECONDS
    assert not sessions.valid(token)


def test_the_hash_is_salted_and_checked() -> None:
    assert make_hash(PASSWORD) != HASH
    assert PASSWORD not in HASH
    assert "$" not in HASH
    with pytest.raises(ValueError, match="at least 12"):
        make_hash("short")
    with pytest.raises(ValueError, match="not a hash"):
        Sessions(PASSWORD)


@pytest.mark.parametrize(
    ("host", "names"),
    [("0.0.0.0", ["localhost"]), ("localhost", ["localhost", "laptop.example.ts.net"])],
)
def test_without_a_login_the_server_stays_on_this_computer(
    monkeypatch: pytest.MonkeyPatch, host: str, names: list[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["api", "--host", host])
    settings = Settings(api_password_hash=None, api_hosts=names)
    monkeypatch.setattr(server, "get_settings", lambda: settings)
    with pytest.raises(SystemExit, match="only works for this computer"):
        server.main()


def test_the_command_prints_a_line_that_works(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("getpass.getpass", lambda prompt: PASSWORD)
    login.main()
    line = capsys.readouterr().out.strip().splitlines()[-1]
    assert Sessions(line.removeprefix("CT_API_PASSWORD_HASH=")).log_in(PASSWORD)


def _guess(c: TestClient, forwarded: str) -> int:
    headers = {"x-forwarded-for": forwarded}
    return c.post("/login", data={"password": "wrong"}, headers=headers).status_code


def test_behind_a_proxy_only_the_address_it_added_counts(tmp_path: Path) -> None:
    app = create_app(
        FakeBackend(),
        RateLimiter(100, 60.0),
        ["localhost"],
        tmp_path,
        Sessions(HASH),
        behind_proxy=True,
    )
    c = TestClient(app, base_url="http://localhost", follow_redirects=False)
    # A new made-up address in front of the real one each time does not give new attempts.
    for i in range(LOGIN_ATTEMPTS):
        assert _guess(c, f"10.0.0.{i}, 203.0.113.7") == 401
    assert _guess(c, "10.0.0.99, 203.0.113.7") == 429
    assert _guess(c, "203.0.113.8") == 401  # somebody else is not locked out


def test_without_a_proxy_the_header_is_not_believed(tmp_path: Path) -> None:
    c, _ = client(tmp_path)
    for i in range(LOGIN_ATTEMPTS):
        assert _guess(c, f"203.0.113.{i}") == 401
    assert _guess(c, "203.0.113.99") == 429

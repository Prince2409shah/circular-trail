"""Start the server: uv run python -m circulartrail.api"""

import argparse
from pathlib import Path

import uvicorn

from circulartrail.api.app import create_app
from circulartrail.api.limits import RateLimiter
from circulartrail.api.login import Sessions
from circulartrail.api.service import Service
from circulartrail.config import get_settings

THIS_COMPUTER = {"localhost", "127.0.0.1", "::1"}
WEB = Path("web/out")  # made by "npm run build" in web/


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    # "localhost" listens on 127.0.0.1 and on ::1. With only the first, programs on Windows that
    # try ::1 before it lose two seconds on each new connection (C7.3).
    ap.add_argument("--host", default="localhost", help="0.0.0.0 inside a container")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    settings = get_settings()
    password = settings.api_password_hash
    # Another name in api_hosts means that a tunnel or a proxy brings visitors from outside.
    if not password and not {args.host, *settings.api_hosts} <= THIS_COMPUTER:
        raise SystemExit(
            "Without a login this server only works for this computer. "
            "Make a password with: python -m circulartrail.api.login"
        )
    web = args.root / WEB
    if not web.is_dir():
        print(f"No web page in {WEB}: run 'npm install' and 'npm run build' in web/ first.")
    app = create_app(
        Service(settings, args.root),
        RateLimiter(settings.api_questions_per_minute, 60.0),
        settings.api_hosts,
        web,
        Sessions(password.get_secret_value()) if password else None,
        settings.api_https,
        settings.api_behind_proxy,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()

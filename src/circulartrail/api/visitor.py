"""Who is asking, when a proxy we do not run stands in front of the server (Cloud Run, ADR-030).

Every connection then comes from the proxy, so the limits on guessing and on questions would count
all visitors as one. The proxy adds the visitor's address at the END of X-Forwarded-For. Whatever
stands before it was sent by the visitor and can be made up, so only the last address counts.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send


class VisitorAddress:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            # A visitor can send the header several times: the proxy's part is in the last one.
            sent = Headers(scope=scope).getlist("x-forwarded-for")
            address = sent[-1].rsplit(",", 1)[-1].strip() if sent else ""
            if address:
                scope = {**scope, "client": (address, 0)}
        await self._app(scope, receive, send)

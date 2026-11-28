"""Protection for an API that has no login.

The app listens on 127.0.0.1 only, but any web page the user opens can still
send requests there (a form post, a fetch with `no-cors`) or point its own host
name at 127.0.0.1 (DNS rebinding). Two checks close that:

* the Host header must name this machine, and
* a request that changes something must not come from a foreign Origin.

Browsers always send an Origin with such a request; the MCP server and curl
send none and pass.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _host_name(host_header: str) -> str:
    """The name part of a Host header or an Origin, without scheme and port."""
    candidate = host_header if "//" in host_header else f"//{host_header}"
    try:
        return (urlsplit(candidate).hostname or "").lower()
    except ValueError:
        return ""


class LocalOnlyMiddleware:
    def __init__(self, app: ASGIApp, allowed_hosts: frozenset[str] | None = None) -> None:
        self.app = app
        self.allowed_hosts = frozenset(allowed_hosts) if allowed_hosts is not None else LOCAL_HOSTS

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope["headers"]}
        if _host_name(headers.get("host", "")) not in self.allowed_hosts:
            await PlainTextResponse("foreign host", status_code=403)(scope, receive, send)
            return
        origin = headers.get("origin")
        if scope["method"] in CHANGING_METHODS and origin is not None:
            if _host_name(origin) not in self.allowed_hosts:
                await PlainTextResponse("foreign origin", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)

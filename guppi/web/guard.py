"""Protection for an API that has no login.

The app listens on 127.0.0.1 only, but any web page the user opens can still
send requests there (a form post, a fetch with `no-cors`) or point its own host
name at 127.0.0.1 (DNS rebinding). Two checks close that:

* the Host header must name this machine, and
* a request that changes something must not come from a foreign Origin.

Browsers always send an Origin with such a request; the MCP server and curl
send none and pass.

On an Android phone every installed app can reach 127.0.0.1 (E169). There the
app starts the backend with GUPPI_ACCESS_TOKEN, and every request has to carry
that token — as the cookie its WebView holds, or as the X-Guppi-Token header.
"""

from __future__ import annotations

import hmac
import os
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
TOKEN_COOKIE = "guppi_token"
TOKEN_HEADER = "x-guppi-token"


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
        self.token = os.environ.get("GUPPI_ACCESS_TOKEN", "")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope["headers"]}
        if self.token and not self._carries_token(headers):
            await PlainTextResponse("no access token", status_code=403)(scope, receive, send)
            return
        if _host_name(headers.get("host", "")) not in self.allowed_hosts:
            await PlainTextResponse("foreign host", status_code=403)(scope, receive, send)
            return
        origin = headers.get("origin")
        if scope["method"] in CHANGING_METHODS and origin is not None:
            if _host_name(origin) not in self.allowed_hosts:
                await PlainTextResponse("foreign origin", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _carries_token(self, headers: dict[str, str]) -> bool:
        given = headers.get(TOKEN_HEADER, "")
        if not given:
            cookie = SimpleCookie()
            try:
                cookie.load(headers.get("cookie", ""))
            except Exception:  # noqa: BLE001 — a malformed cookie header carries no token
                return False
            given = cookie[TOKEN_COOKIE].value if TOKEN_COOKIE in cookie else ""
        return hmac.compare_digest(given.encode(), self.token.encode())

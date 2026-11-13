"""HTTP client for the local GUPPI API. Only GET/POST/PATCH are ever sent (no delete)."""
from typing import Any

import httpx

from .config import Config

ALLOWED_METHODS = frozenset({"GET", "POST", "PATCH"})


class MethodNotAllowedError(Exception):
    pass


class GuppiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}" if status else message)
        self.status = status
        self.message = message


def _detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:300]
    detail = data.get("detail") if isinstance(data, dict) else None
    if isinstance(detail, list):  # FastAPI validation errors
        return "; ".join(
            f"{'.'.join(str(p) for p in d.get('loc', [])[1:])}: {d.get('msg', '')}" for d in detail
        )
    return str(detail or resp.text[:300])


class GuppiClient:
    def __init__(self, config: Config, transport: httpx.BaseTransport | None = None):
        self.base_url = config.base_url
        self._http = httpx.Client(
            base_url=config.base_url, headers={"Accept": "application/json"}, timeout=30, transport=transport
        )

    def request(self, method: str, path: str, *, params: dict | None = None, json: Any = None) -> Any:
        method = method.upper()
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowedError(f"HTTP-Methode {method} ist nicht erlaubt (nur lesen/bearbeiten).")
        try:
            resp = self._http.request(method, path, params=params, json=json)
        except httpx.ConnectError:
            raise GuppiError(0, f"GUPPI ist unter {self.base_url} nicht erreichbar – läuft die App (`make run`)?") from None
        except httpx.HTTPError as e:
            raise GuppiError(0, f"Verbindungsfehler: {type(e).__name__}") from None
        if resp.status_code == 404:
            raise GuppiError(404, "Nicht gefunden")
        if resp.status_code >= 400:
            raise GuppiError(resp.status_code, _detail(resp))
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

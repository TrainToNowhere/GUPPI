"""Where the GUPPI API runs: GUPPI_URL, default the fixed local port of the app."""
import os
from dataclasses import dataclass
from typing import Mapping

DEFAULT_URL = "http://127.0.0.1:8765"


@dataclass(frozen=True)
class Config:
    base_url: str


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    url = (env.get("GUPPI_URL") or DEFAULT_URL).strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = f"http://{url}"
    return Config(base_url=url)

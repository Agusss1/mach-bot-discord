"""Descargas HTTP con reintentos (sin dependencias externas)."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger(__name__)
USER_AGENT = "MACH-knowledge-importer/0.1 (simulador geopolitico; importacion de datos abiertos)"


def fetch_bytes(url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None,
                retries: int = 4, timeout: int = 120) -> bytes:
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 401, 403, 404):
                break
            wait = 2 ** attempt
            log.warning("Fallo descargando %s (%s); reintento en %ss", url, exc, wait)
            time.sleep(wait)
    raise RuntimeError(f"No se pudo descargar {url}: {last}")


def fetch_json(url: str, **kw) -> Any:
    return json.loads(fetch_bytes(url, **kw).decode("utf-8"))


def sparql(endpoint: str, query: str) -> list[dict[str, Any]]:
    body = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    data = fetch_json(
        endpoint, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/sparql-results+json"},
        timeout=180,
    )
    return data["results"]["bindings"]

"""One retry policy for every outbound model call (LLM, embeddings, translator).

A request is retried only when the failure is temporary: a timeout, a dropped connection, or HTTP 429 /
500 / 502 / 503 / 504. Two retries at most, 0.5 s then 1.5 s apart (or the server's Retry-After, capped
at 5 s), so a request never waits more than a few seconds longer than its own timeout. Any other error
is raised at once. Callers keep their own fallbacks; this module never invents a response.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}
DELAYS = (0.5, 1.5)


def _wait(resp: "httpx.Response | None", default: float) -> float:
    if resp is not None:
        try:
            return min(5.0, max(0.0, float(resp.headers.get("retry-after", default))))
        except ValueError:
            pass
    return default


def post(client: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
    """``client.post`` with the retry policy; returns a response with a successful status or raises."""
    last: Exception | None = None
    for attempt in range(len(DELAYS) + 1):
        try:
            r = client.post(url, **kwargs)
            if r.status_code in RETRY_STATUS and attempt < len(DELAYS):
                time.sleep(_wait(r, DELAYS[attempt]))
                continue
            r.raise_for_status()
            return r
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = exc
            if attempt < len(DELAYS):
                time.sleep(DELAYS[attempt])
                continue
            raise
    raise last or RuntimeError("unreachable")  # pragma: no cover

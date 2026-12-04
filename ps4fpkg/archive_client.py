"""HTTP layer: polite, retrying archive.org requests with optional cookies.

Uses only the standard library so the tool has no install step.

Politeness rules enforced here:

* every request goes through :class:`RateLimiter` (default 2 s, jittered)
* 429/503/5xx are retried with exponential backoff
* a 401/403 raises :class:`AuthRequired` instead of hammering the server
"""

from __future__ import annotations

import json
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from . import constants
from .cookies import Cookie, cookie_dict


class ArchiveError(Exception):
    """Generic failure talking to archive.org."""


class AuthRequired(ArchiveError):
    """The item needs a logged-in archive.org session."""


class NotFound(ArchiveError):
    """The requested item/resource does not exist."""


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

class RateLimiter:
    """Serialises requests so consecutive calls are at least *interval* apart."""

    def __init__(self, interval: float = constants.DEFAULT_RATE_LIMIT,
                 jitter: float = 0.5):
        self.interval = max(0.0, float(interval))
        self.jitter = max(0.0, float(jitter))
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._last + self.interval - now
            if delay > 0:
                if self.jitter:
                    delay += random.uniform(0, self.jitter)
                time.sleep(delay)
            self._last = time.monotonic()


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

ProgressFn = Callable[[str], None]


@dataclass
class ArchiveClient:
    """Minimal archive.org client with cookie support and retries."""

    user_agent: str = constants.DEFAULT_USER_AGENT
    rate_limit: float = constants.DEFAULT_RATE_LIMIT
    max_retries: int = 3
    timeout: float = 45.0
    cookies: list[Cookie] = field(default_factory=list)
    log: ProgressFn | None = None

    def __post_init__(self) -> None:
        self._limiter = RateLimiter(self.rate_limit)
        self._cookie_header = "; ".join(
            f"{name}={value}" for name, value in cookie_dict(self.cookies).items()
        )
        self._last_status: int | None = None
        self.request_count = 0

    # -- internals -------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        }
        if self._cookie_header:
            headers["Cookie"] = self._cookie_header
        return headers

    def _note(self, message: str) -> None:
        if self.log:
            try:
                self.log(message)
            except Exception:  # noqa: BLE001 - logging must never break a request
                pass

    def get(self, url: str, *, accept: str | None = None,
            allow_404: bool = False) -> bytes:
        """GET *url*, returning the body. Raises ArchiveError subclasses."""
        headers = self._headers()
        if accept:
            headers["Accept"] = accept

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._limiter.wait()
            request = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    self.request_count += 1
                    self._last_status = response.status
                    return response.read()
            except urllib.error.HTTPError as exc:
                self.request_count += 1
                self._last_status = exc.code
                body = b""
                try:
                    body = exc.read()
                except Exception:  # noqa: BLE001
                    pass
                if exc.code in (401, 403):
                    raise AuthRequired(
                        f"HTTP {exc.code} for {url} - this item needs a logged-in "
                        "archive.org cookie (ps4fpkg cookies import/paste)."
                    ) from exc
                if exc.code == 404:
                    if allow_404:
                        return b""
                    raise NotFound(f"HTTP 404 for {url}") from exc
                if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    wait = (2 ** attempt) + random.uniform(0, 1)
                    self._note(
                        f"  HTTP {exc.code}; retry {attempt + 1}/{self.max_retries - 1} "
                        f"in {wait:.1f}s"
                    )
                    time.sleep(wait)
                    continue
                snippet = body[:200].decode("utf-8", "replace").replace("\n", " ")
                raise ArchiveError(f"HTTP {exc.code} for {url} ({snippet})") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self.request_count += 1
                last_error = exc
                if attempt + 1 < self.max_retries:
                    wait = (2 ** attempt) + random.uniform(0, 1)
                    self._note(
                        f"  network error ({exc}); retry {attempt + 1}/"
                        f"{self.max_retries - 1} in {wait:.1f}s"
                    )
                    time.sleep(wait)
                    continue
                raise ArchiveError(f"network error for {url}: {exc}") from exc
        raise ArchiveError(f"request failed for {url}: {last_error}")

    # -- high level calls --------------------------------------------------

    def get_metadata(self, item: str) -> dict:
        """Fetch ``/metadata/{item}`` as parsed JSON."""
        url = f"{constants.ARCHIVE_BASE}/metadata/{urllib.parse.quote(item)}"
        raw = self.get(url, accept="application/json")
        try:
            data = json.loads(raw.decode("utf-8", "replace") or "{}")
        except json.JSONDecodeError as exc:
            raise ArchiveError(f"metadata for {item} was not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ArchiveError(f"metadata for {item} had unexpected shape")
        return data

    def head(self, url: str) -> int:
        """Issue a HEAD request and return the final status code."""
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._limiter.wait()
            request = urllib.request.Request(url, headers=self._headers(), method="HEAD")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    self.request_count += 1
                    self._last_status = response.status
                    return response.status
            except urllib.error.HTTPError as exc:
                self.request_count += 1
                self._last_status = exc.code
                if exc.code in (401, 403):
                    return exc.code
                if exc.code == 404:
                    return 404
                if attempt + 1 < self.max_retries:
                    time.sleep((2 ** attempt) + random.uniform(0, 1))
                    continue
                return exc.code
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self.request_count += 1
                last_error = exc
                if attempt + 1 < self.max_retries:
                    time.sleep((2 ** attempt) + random.uniform(0, 1))
                    continue
                raise ArchiveError(f"HEAD failed for {url}: {last_error}") from exc
        raise ArchiveError(f"HEAD failed for {url}: {last_error}")

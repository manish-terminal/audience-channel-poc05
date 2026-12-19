"""T5: the only module that makes network calls.

Handles timeouts, bounded retries with backoff, a disk cache, robots.txt and a request budget.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "audience-poc/0.1"  # generic on purpose: no contact details
CACHE_TTL_SECONDS = 7 * 86400


class SourceBlocked(Exception):
    """403/429 from a source. Never retried; the adapter stops for the run."""


class BudgetExhausted(Exception):
    """The per-run request budget is used up."""


class RobotsDisallowed(Exception):
    """robots.txt disallows this URL for our user agent."""


class Budget:
    def __init__(self, max_requests: int):
        self.max_requests = max_requests
        self.used = 0

    def spend(self) -> None:
        if self.used >= self.max_requests:
            raise BudgetExhausted(f"request budget of {self.max_requests} used up")
        self.used += 1


class HttpClient:
    def __init__(
        self,
        budget: Budget,
        cache_dir: Path = Path(".cache/http"),
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ):
        self.budget = budget
        self.cache_dir = cache_dir
        self.sleep = sleep
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        )
        self._robots: dict[str, RobotFileParser | None] = {}

    # ----------------------------------------------------------------- internals
    def _cache_path(self, kind: str, url: str, params: dict | None) -> Path:
        raw = f"{kind} {url} {sorted((params or {}).items())}"
        return self.cache_dir / f"{hashlib.sha256(raw.encode()).hexdigest()}.{kind}"

    def _fresh(self, path: Path) -> bool:
        return path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_SECONDS

    def _request(self, url: str, params: dict | None) -> httpx.Response:
        """GET with retries. 403/429 raise SourceBlocked immediately; 5xx and network errors retry."""
        last_exc: Exception | None = None
        for attempt in range(3):
            self.budget.spend()
            try:
                r = self.client.get(url, params=params)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_exc = e
            else:
                if r.status_code in (403, 429):
                    raise SourceBlocked(f"{r.status_code} from {urlsplit(url).netloc}")
                if r.status_code < 500:
                    r.raise_for_status()
                    return r
                last_exc = httpx.HTTPStatusError(
                    f"server error {r.status_code}", request=r.request, response=r
                )
            if attempt < 2:
                self.sleep(0.5 * 2**attempt + random.uniform(0, 0.3))
        assert last_exc is not None
        raise last_exc

    # -------------------------------------------------------------------- public
    def get_json(self, url: str, params: dict | None = None) -> dict:
        path = self._cache_path("json", url, params)
        if self._fresh(path):
            return json.loads(path.read_text(encoding="utf-8"))
        data = self._request(url, params).json()
        path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def allowed(self, url: str) -> bool:
        """robots.txt check. 4xx on robots.txt means allow-all; 5xx means disallow (per RFC 9309 spirit)."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = self._request(f"{origin}/robots.txt", None)
                rp.parse(r.text.splitlines())
            except SourceBlocked:
                rp = None  # treat 403/429 on robots as "do not fetch this host"
            except BudgetExhausted:
                raise
            except Exception:
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        if rp is None:
            return False
        return rp.can_fetch(USER_AGENT, url)

    def get_html(self, url: str) -> str:
        if not self.allowed(url):
            raise RobotsDisallowed(url)
        path = self._cache_path("html", url, None)
        if self._fresh(path):
            return path.read_text(encoding="utf-8")
        text = self._request(url, None).text
        path.write_text(text, encoding="utf-8")
        return text

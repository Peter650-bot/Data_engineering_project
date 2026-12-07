"""A polite HTTP client shared by every extractor.

* one honest User-Agent for every request;
* a per-host rate limit shared by all threads (token spacing);
* retries with exponential back-off and jitter on 429, 5xx and network errors,
  honouring the server's Retry-After header;
* a 404 is an answer, not an error: it is returned at once and never retried.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional
from urllib.parse import urlparse

import requests

from src import config

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class RateLimiter:
    """At most `rate` requests per second for one host, across threads."""

    def __init__(self, rate: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.interval = 1.0 / rate if rate > 0 else 0.0
        self._next = 0.0
        self._lock = threading.Lock()
        self._clock, self._sleep = clock, sleep

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            slot = max(now, self._next)
            self._next = slot + self.interval
        delay = slot - now
        if delay > 0:
            self._sleep(delay)


@dataclass
class FetchResult:
    url: str
    status: int                 # HTTP status, or 0 if no answer was ever received
    content: Optional[bytes]
    attempts: int
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.status == 200 and self.content is not None


class PoliteSession:
    def __init__(self, session: Optional[requests.Session] = None,
                 rate_limits: Optional[Dict[str, float]] = None,
                 max_retries: int = config.HTTP_MAX_RETRIES,
                 backoff_base: float = config.HTTP_BACKOFF_BASE,
                 timeout: float = config.HTTP_TIMEOUT,
                 sleep: Callable[[float], None] = time.sleep):
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = config.USER_AGENT
        self.rate_limits = dict(config.RATE_LIMITS if rate_limits is None else rate_limits)
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.timeout = timeout
        self._sleep = sleep
        self._limiters: Dict[str, RateLimiter] = {}
        self._lock = threading.Lock()
        self.stats = {"requests": 0, "retries": 0, "failures": 0}

    def _limiter(self, host: str) -> RateLimiter:
        with self._lock:
            if host not in self._limiters:
                rate = self.rate_limits.get(host, config.DEFAULT_RATE)
                self._limiters[host] = RateLimiter(rate, sleep=self._sleep)
            return self._limiters[host]

    def _backoff(self, attempt: int, retry_after: Optional[str]) -> float:
        if retry_after:
            try:
                return min(float(retry_after), 120.0)
            except ValueError:
                pass
        return self.backoff_base * (2 ** attempt) + random.uniform(0, self.backoff_base)

    def get(self, url: str) -> FetchResult:
        limiter = self._limiter(urlparse(url).netloc)
        last_error, status = None, 0
        for attempt in range(self.max_retries + 1):
            limiter.wait()
            with self._lock:
                self.stats["requests"] += 1
            retry_after = None
            try:
                r = self.session.get(url, timeout=self.timeout)
                status = r.status_code
                if status == 200:
                    return FetchResult(url, 200, r.content, attempt + 1)
                if status not in RETRYABLE_STATUS:
                    # 404 and other client errors: a definitive answer
                    return FetchResult(url, status, None, attempt + 1, f"HTTP {status}")
                retry_after = r.headers.get("Retry-After")
                last_error = f"HTTP {status}"
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            if attempt < self.max_retries:
                wait = self._backoff(attempt, retry_after)
                with self._lock:
                    self.stats["retries"] += 1
                log.warning("retry %d/%d in %.1fs for %s (%s)",
                            attempt + 1, self.max_retries, wait, url, last_error)
                self._sleep(wait)
        with self._lock:
            self.stats["failures"] += 1
        log.error("giving up on %s after %d attempts (%s)", url, self.max_retries + 1, last_error)
        return FetchResult(url, status, None, self.max_retries + 1, last_error)

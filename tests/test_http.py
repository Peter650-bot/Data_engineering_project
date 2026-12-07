"""Politeness and error handling of the HTTP client, without network."""
import requests

from src import config
from src.common.http import PoliteSession, RateLimiter


class FakeResponse:
    def __init__(self, status, content=b"{}", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls, self.headers = list(responses), 0, {}

    def get(self, url, timeout):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _client(responses, sleeps):
    # rate 0 = no spacing, so `sleeps` records only the back-off waits
    return PoliteSession(session=FakeSession(responses), rate_limits={"example.org": 0}, max_retries=3,
                         backoff_base=1.0, sleep=sleeps.append)


def test_retries_on_5xx_and_network_errors_then_succeeds():
    sleeps = []
    c = _client([FakeResponse(503), requests.ConnectionError("reset"), FakeResponse(200, b"ok")], sleeps)
    r = c.get("https://example.org/x")
    assert r.ok and r.content == b"ok" and r.attempts == 3
    assert c.stats == {"requests": 3, "retries": 2, "failures": 0}
    assert sleeps[0] >= 1.0 and sleeps[1] >= 2.0            # exponential back-off


def test_404_is_an_answer_not_retried():
    sleeps = []
    c = _client([FakeResponse(404)], sleeps)
    r = c.get("https://example.org/missing")
    assert r.status == 404 and not r.ok and r.attempts == 1 and c.session.calls == 1


def test_retry_after_header_is_honoured_and_failure_is_reported():
    sleeps = []
    c = _client([FakeResponse(429, headers={"Retry-After": "7"})] * 4, sleeps)
    r = c.get("https://example.org/busy")
    assert not r.ok and r.status == 429 and r.attempts == 4
    assert sleeps == [7.0, 7.0, 7.0] and c.stats["failures"] == 1


def test_rate_limiter_spaces_requests():
    now, slept = [0.0], []
    rl = RateLimiter(rate=4.0, clock=lambda: now[0], sleep=slept.append)
    for _ in range(3):
        rl.wait()
    assert slept == [0.25, 0.5]                              # 4 req/s -> 0.25 s apart


def test_user_agent_is_honest():
    c = PoliteSession(session=FakeSession([]))
    assert c.session.headers["User-Agent"].startswith("DSC620-cryptic-site-pipeline/")
    assert "course project" in config.USER_AGENT

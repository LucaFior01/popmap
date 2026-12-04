import httpx
import pytest

from popmap.http import USER_AGENT, RateLimitedError, SourceUnavailableError, ThrottledClient


class FakeTime:
    """A clock that only moves when the code under test sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(statuses: list[int], fake_time: FakeTime) -> tuple[ThrottledClient, list[str]]:
    """A client whose server answers with `statuses` in turn; also returns the requested URLs."""
    requested: list[str] = []
    remaining = list(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        assert request.headers["User-Agent"] == USER_AGENT
        return httpx.Response(remaining.pop(0), content=b"body")

    client = ThrottledClient(
        transport=httpx.MockTransport(handler), sleep=fake_time.sleep, clock=fake_time.clock
    )
    return client, requested


def test_first_request_does_not_wait_and_returns_body():
    t = FakeTime()
    client, _ = make_client([200], t)
    assert client.get("https://example.org/a").content == b"body"
    assert t.sleeps == []


def test_consecutive_requests_are_at_least_15_seconds_apart():
    t = FakeTime()
    client, _ = make_client([200, 200], t)
    client.get("https://example.org/a")
    t.now += 4  # some work happens between the two requests
    client.get("https://example.org/b")
    assert t.sleeps == [11]


def test_server_errors_are_retried_with_growing_pauses():
    t = FakeTime()
    client, requested = make_client([503, 500, 200], t)
    assert client.get("https://example.org/a").status_code == 200
    assert len(requested) == 3
    assert t.sleeps == [30, 60]  # backoff; long enough that the throttle adds nothing


def test_gives_up_after_max_attempts():
    t = FakeTime()
    client, requested = make_client([500, 500, 500, 500], t)
    with pytest.raises(SourceUnavailableError, match="4 attempt"):
        client.get("https://example.org/a")
    assert len(requested) == 4


def test_429_stops_immediately_without_retrying():
    t = FakeTime()
    client, requested = make_client([429, 200], t)
    with pytest.raises(RateLimitedError, match="429"):
        client.get("https://example.org/a")
    assert len(requested) == 1


def test_404_is_not_retried():
    t = FakeTime()
    client, requested = make_client([404], t)
    with pytest.raises(SourceUnavailableError, match="HTTP 404"):
        client.get("https://example.org/a")
    assert len(requested) == 1


def test_network_errors_are_retried():
    t = FakeTime()
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200)

    client = ThrottledClient(transport=httpx.MockTransport(handler), sleep=t.sleep, clock=t.clock)
    assert client.get("https://example.org/a").status_code == 200
    assert calls == 2


def test_per_request_attempts_and_headers():
    t = FakeTime()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Accept"])
        return httpx.Response(503)

    client = ThrottledClient(transport=httpx.MockTransport(handler), sleep=t.sleep, clock=t.clock)
    with pytest.raises(SourceUnavailableError, match="1 attempt"):
        client.get("https://example.org/a", headers={"Accept": "text/csv"}, max_attempts=1)
    assert seen == ["text/csv"]

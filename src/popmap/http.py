"""Polite, patient HTTP access to the statistical offices.

ISTAT blocks an IP address for one to two days when its SDMX service gets
more than 5 requests a minute (SPEC section 2), and its other hosts publish
no limit at all. So every request to ISTAT goes through one `ThrottledClient`,
which waits at least `min_interval_s` between requests (15 seconds, SPEC
section 7), retries server errors with growing pauses, and stops at once on
HTTP 429: retrying a rate-limit refusal is how an IP gets blocked.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

USER_AGENT = "popmap-pipeline/0.1 (population map; respects published rate limits)"

# Server-side failures worth another try. 429 is deliberately absent (see module docstring).
RETRYABLE_STATUS = {500, 502, 503, 504}


class SourceUnavailableError(RuntimeError):
    """A source refused the request or kept failing.

    The pipeline catches this at the top, keeps the last good data and fails
    the run with this message (SPEC section 7), so the message must say what
    to do next.
    """


class RateLimitedError(SourceUnavailableError):
    """The source answered HTTP 429: stop sending it requests for this run."""


@dataclass
class ThrottledClient:
    """An HTTP client that spaces out requests and retries transient failures.

    One instance should be shared by every request to the same organisation,
    because the throttle only knows about requests made through it.
    """

    min_interval_s: float = 15.0
    max_attempts: int = 4
    backoff_base_s: float = 30.0
    timeout_s: float = 300.0
    # Injected so tests can run without a network and without really waiting.
    transport: httpx.BaseTransport | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    _last_request_at: float | None = field(default=None, init=False)

    def get(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        max_attempts: int | None = None,
    ) -> httpx.Response:
        """GET `url` and return the successful response, or raise `SourceUnavailableError`.

        `headers` are sent in addition to the User-Agent. `max_attempts`
        overrides the client's default for this request only.
        """
        attempts = self.max_attempts if max_attempts is None else max_attempts
        with httpx.Client(
            transport=self.transport,
            timeout=self.timeout_s,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, **(headers or {})},
        ) as client:
            for attempt in range(1, attempts + 1):
                self._wait_for_turn()
                try:
                    response = client.get(url)
                except httpx.TransportError as error:
                    problem = f"{type(error).__name__}: {error}"
                else:
                    if response.status_code == 429:
                        raise RateLimitedError(
                            f"{url} answered 429 Too Many Requests. The rate limit is used up, "
                            "possibly by other users of the same IP address (GitHub Actions "
                            "runners share IPs). Keep the last good data and try again in a day "
                            "or two. Do not retry now: that can get the IP blocked."
                        )
                    if response.is_success:
                        return response
                    problem = f"HTTP {response.status_code}"
                    if response.status_code not in RETRYABLE_STATUS:
                        break
                if attempt < attempts:
                    # 30 s, 60 s, 120 s: give an overloaded server time to recover.
                    self.sleep(self.backoff_base_s * 2 ** (attempt - 1))
        raise SourceUnavailableError(
            f"{url} failed after {attempt} attempt(s), last problem: {problem}. "
            "If the address has moved, the page that links to it has probably changed."
        )

    def _wait_for_turn(self) -> None:
        """Sleep until at least `min_interval_s` has passed since the previous request."""
        now = self.clock()
        if self._last_request_at is not None:
            remaining = self.min_interval_s - (now - self._last_request_at)
            if remaining > 0:
                self.sleep(remaining)
                now += remaining
        self._last_request_at = now

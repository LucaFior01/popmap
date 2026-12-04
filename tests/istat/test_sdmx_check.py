"""Tests for the SDMX cross-check, using two real SDMX-CSV responses for Roma (4 December 2026).

- POPRES1, 2025-2026: 2,747,290 and 2,745,062 (2026 flagged "e").
- RICPOPRES2011, 2019: 2,820,219.
"""

from pathlib import Path

import httpx
import pandas as pd
import pytest

from popmap.http import RateLimitedError, ThrottledClient
from popmap.istat.sdmx_check import (
    POSAS_FLOW,
    RECONSTRUCTION_FLOW,
    CrossCheckMismatchError,
    Observation,
    cross_check,
    data_url,
    parse_sdmx_csv,
    posas_key,
    reconstruction_key,
)

FIXTURES = Path(__file__).parent / "fixtures"
POSAS_RESPONSE = (FIXTURES / "sdmx_popres1_roma_2025_2026.csv").read_text(encoding="utf-8")
RECON_RESPONSE = (FIXTURES / "sdmx_ricpopres_roma_2019.csv").read_text(encoding="utf-8")
ROMA = "058091"


def posas_table(value_2026: int = 2745062, estimate_2026: bool = True) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "municipality_code": [ROMA, ROMA, "001272"],
            "year": [2025, 2026, 2026],
            "population": [2747290, value_2026, 855654],
            "is_estimate": [False, estimate_2026, True],
        }
    )


def reconstruction_table() -> pd.DataFrame:
    return pd.DataFrame({"municipality_code": [ROMA], "year": [2019], "population": [2820219]})


def fake_sdmx(
    responses: dict[str, httpx.Response], requested: list[httpx.Request]
) -> ThrottledClient:
    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request)
        flow = request.url.path.split("/")[-2]
        return responses[flow]

    return ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


def answering() -> dict[str, httpx.Response]:
    return {
        POSAS_FLOW: httpx.Response(200, text=POSAS_RESPONSE),
        RECONSTRUCTION_FLOW: httpx.Response(200, text=RECON_RESPONSE),
    }


def test_keys_follow_each_dataflows_dimension_order():
    assert posas_key(ROMA) == "A.058091.JAN.9.TOTAL.99"  # ...SEX.AGE...
    assert reconstruction_key(ROMA) == "A.058091.JAN.TOTAL.9.TOTAL"  # ...AGE.SEX...


def test_data_url():
    assert data_url(POSAS_FLOW, posas_key(ROMA), 2019, 2026) == (
        "https://esploradati.istat.it/SDMXWS/rest/data/22_289_DF_DCIS_POPRES1_24/"
        "A.058091.JAN.9.TOTAL.99?startPeriod=2019&endPeriod=2026"
    )


def test_parses_real_response_with_estimate_flag():
    assert parse_sdmx_csv(POSAS_RESPONSE) == {
        2025: Observation(2747290, ""),
        2026: Observation(2745062, "e"),
    }


def test_matching_values_pass_and_ask_for_csv_once_per_dataflow():
    requested: list[httpx.Request] = []
    report = cross_check(fake_sdmx(answering(), requested), posas_table(), reconstruction_table())
    assert report.status == "ok"
    assert len(report.comparisons) == 3
    assert "3 values" in report.summary()
    assert len(requested) == 2
    assert all(r.headers["Accept"].startswith("application/vnd.sdmx.data+csv") for r in requested)
    assert "startPeriod=2025&endPeriod=2026" in str(requested[0].url)  # years taken from the bulk


def test_different_value_fails_the_run():
    with pytest.raises(CrossCheckMismatchError, match="2026: SDMX 2745062"):
        cross_check(
            fake_sdmx(answering(), []), posas_table(value_2026=2745000), reconstruction_table()
        )


def test_different_estimate_flag_fails_the_run():
    with pytest.raises(CrossCheckMismatchError, match="estimate True"):
        cross_check(
            fake_sdmx(answering(), []), posas_table(estimate_2026=False), reconstruction_table()
        )


def test_server_error_skips_without_retrying():
    requested: list[httpx.Request] = []
    responses = {**answering(), POSAS_FLOW: httpx.Response(500)}
    report = cross_check(fake_sdmx(responses, requested), posas_table(), reconstruction_table())
    assert report.status == "skipped"
    assert "HTTP 500" in report.summary()
    assert len(requested) == 1  # no retry, and the second dataflow is not asked either


def test_timeout_skips():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client = ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)
    report = cross_check(client, posas_table(), reconstruction_table())
    assert report.status == "skipped"
    assert "ReadTimeout" in (report.skipped_reason or "")


def test_rate_limit_stops_the_run():
    responses = {**answering(), POSAS_FLOW: httpx.Response(429)}
    with pytest.raises(RateLimitedError):
        cross_check(fake_sdmx(responses, []), posas_table(), reconstruction_table())

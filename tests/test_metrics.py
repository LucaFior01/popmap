"""Metric properties (SPEC section 9) and the cases shared with the front end."""

import json
import math
from pathlib import Path

import pytest

from popmap.metrics import (
    absolute_change,
    annualised_rate,
    decimal_year,
    index,
    percent_change,
    relative_index,
    spans_break,
)

CASES = json.loads((Path(__file__).parent / "fixtures" / "metrics_cases.json").read_text())
TOL = CASES["tolerance"]
BREAKS = [tuple(pair) for pair in CASES["breaks"]]


@pytest.mark.parametrize("case", CASES["cases"])
def test_shared_cases(case):
    pb, pt, b, t = case["p_base"], case["p_comparison"], case["base"], case["comparison"]
    assert index(pb, pt) == pytest.approx(case["index"], abs=TOL)
    assert percent_change(pb, pt) == pytest.approx(case["percent_change"], abs=TOL)
    assert absolute_change(pb, pt) == case["absolute_change"]
    rate = annualised_rate(
        pb, pt, decimal_year(case["base_date"]), decimal_year(case["comparison_date"])
    )
    if case["annualised"] is None:
        assert math.isnan(rate)
    else:
        assert rate == pytest.approx(case["annualised"], abs=TOL)
    rel = relative_index(index(pb, pt), case["national_index"])
    assert rel == pytest.approx(case["relative_index"], abs=TOL)
    assert spans_break(b, t, BREAKS) is case["spans_break"]


@pytest.mark.parametrize(("ref_date", "expected"), CASES["decimal_years"])
def test_decimal_year(ref_date, expected):
    assert decimal_year(ref_date) == pytest.approx(expected, abs=TOL)


POPULATIONS = [1, 37, 1_000, 52_311, 4_000_000, 59_000_000]


@pytest.mark.parametrize("p", POPULATIONS)
def test_index_is_100_when_t_equals_b(p):
    assert index(p, p) == 100


@pytest.mark.parametrize("pb", POPULATIONS)
@pytest.mark.parametrize("pt", POPULATIONS)
def test_round_trip(pb, pt):
    assert index(pb, pt) * index(pt, pb) == pytest.approx(100**2, rel=1e-12)


@pytest.mark.parametrize("pb", POPULATIONS)
@pytest.mark.parametrize("pt", POPULATIONS)
@pytest.mark.parametrize(("b", "t"), [(2002, 2026), (2010, 2011), (2025, 2003), (1951.84, 2002)])
def test_annualised_rate_compounds_back_to_the_index(pb, pt, b, t):
    rate = annualised_rate(pb, pt, b, t)
    assert (1 + rate) ** (t - b) * 100 == pytest.approx(index(pb, pt), rel=1e-9)

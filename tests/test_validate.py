"""Tests for the validation checks, on small tables shaped like the real ones."""

import json

import httpx
import pandas as pd
import pytest

from popmap.eurostat import DATA_URL
from popmap.harmonise import harmonise
from popmap.http import ThrottledClient
from popmap.validate import (
    REPORT,
    Transfer,
    ValidationError,
    check_balance_join,
    check_census_join,
    check_eurostat_provinces,
    check_eurostat_sardinia,
    check_hierarchy,
    check_nuts_nesting,
    check_overlap,
    validate,
)
from tests.istat.test_adapter import interim, make_adapter  # noqa: F401  (interim is a fixture)

UNITS = pd.DataFrame(
    {
        "level": ["municipality"] * 3 + ["province"] * 2 + ["region"] * 2 + ["country"],
        "code": ["001001", "001002", "111001", "201", "318", "01", "20", "IT"],
        "name": ["A", "B", "C", "Torino", "Cagliari", "Piemonte", "Sardegna", "Italia"],
        "parent_code": ["201", "201", "318", "01", "20", "IT", "IT", None],
        "nuts2": ["ITC1", "ITC1", "ITG2", "ITC1", None, "ITC1", "ITG2", None],
        "nuts3": ["ITC11", "ITC11", "ITG2F", "ITC11", None, None, None, None],
    }
)


def table(torino: int = 1000, sardinia: int = 300) -> pd.DataFrame:
    rows = [
        ("municipality", "001001", 600),
        ("municipality", "001002", torino - 600),
        ("municipality", "111001", sardinia),
        ("province", "201", torino),
        ("province", "318", sardinia),
        ("region", "01", torino),
        ("region", "20", sardinia),
        ("country", "IT", torino + sardinia),
    ]
    return pd.DataFrame(rows, columns=["level", "code", "population"]).assign(year=2025)


def eurostat(torino: int = 1000, sardinia: int = 300) -> pd.DataFrame:
    return pd.DataFrame(
        {"geo": ["ITC11", "ITG2F"], "year": [2025, 2025], "population": [torino, sardinia]}
    )


YEARS = range(2025, 2026)


def test_hierarchy_passes_when_levels_add_up_and_fails_otherwise():
    assert check_hierarchy(table(), UNITS).passed
    broken = table()
    broken.loc[broken["code"] == "01", "population"] += 1
    result = check_hierarchy(broken, UNITS)
    assert not result.passed
    # The region no longer matches its provinces, nor Italy its regions.
    assert {d["code"] for d in result.details} == {"01", "IT"}


def test_overlap_must_be_exact():
    overlap = pd.DataFrame(
        {"ref_code": ["001001"], "year": [2019], "reconstruction": [600], "posas": [601]}
    )
    assert not check_overlap(overlap).passed
    assert check_overlap(overlap.assign(posas=600)).passed


def province_years(years: list[int], values: list[int]) -> pd.DataFrame:
    return pd.DataFrame({"level": "province", "code": "201", "year": years, "population": values})


def test_census_join_allows_small_gaps_only():
    censuses = province_years([1991, 2001], [1000, 1000])
    assert check_census_join(province_years([1992, 2002], [1009, 1009]), censuses).passed
    result = check_census_join(province_years([1992, 2002], [1009, 1011]), censuses)
    assert not result.passed
    assert result.details == [
        {
            "code": "201",
            "census": 2001,
            "census_count": 1000,
            "january_next_year": 1011,
            "tolerance": 0.01,
        }
    ]


def test_census_join_after_1981_allows_the_1982_reconstruction_its_gap():
    # ISTAT's 1982-1991 reconstruction starts 2.3% below the 1981 census in Lodi (ADR 0016).
    censuses = province_years([1981], [1000])
    assert check_census_join(province_years([1982], [977]), censuses).passed
    assert not check_census_join(province_years([1982], [969]), censuses).passed


def province_rows(populations: dict[str, int]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "level": "province",
            "unit_id": ["istat:2026-01-01:province:201"] * len(populations),
            "ref_date": list(populations),
            "population": list(populations.values()),
        }
    )


def test_balance_must_end_on_the_next_january():
    january = province_rows({"2024-01-01": 1000, "2025-01-01": 990})
    assert check_balance_join(january, province_rows({"2025-01-01": 990})).passed
    wrong = check_balance_join(january, province_rows({"2025-01-01": 995}))
    assert not wrong.passed
    assert wrong.details == [
        {
            "unit_id": "istat:2026-01-01:province:201",
            "ref_date": "2025-01-01",
            "balance": 995,
            "january": 990,
        }
    ]
    # A balance year with no 1 January to compare with is a failure, not a pass.
    assert not check_balance_join(january, province_rows({"2026-01-01": 980})).passed


def test_every_province_outside_sardinia_needs_its_own_nuts3():
    assert check_nuts_nesting(UNITS).passed
    missing = UNITS.copy()
    missing.loc[missing["code"] == "201", "nuts3"] = None
    assert not check_nuts_nesting(missing).passed


def test_province_within_tolerance_passes():
    assert check_eurostat_provinces(table(), UNITS, eurostat(torino=1000 + 1), YEARS).passed


def test_province_over_tolerance_fails_with_both_values():
    result = check_eurostat_provinces(table(), UNITS, eurostat(torino=990), YEARS)
    assert not result.passed
    [row] = result.details
    assert (row["code"], row["population"], row["eurostat"], row["relative"]) == (
        "201",
        1000,
        990,
        "+1.010%",
    )


def test_missing_eurostat_year_fails():
    result = check_eurostat_provinces(table(), UNITS, eurostat().iloc[1:], YEARS)
    assert not result.passed


def test_sardinia_is_compared_as_a_region_and_its_provinces_are_listed_as_excluded():
    result = check_eurostat_sardinia(table(), UNITS, eurostat(), YEARS)
    assert result.passed
    assert {"excluded_province": {"code": "318", "name": "Cagliari"}} in result.details
    assert not check_eurostat_sardinia(table(), UNITS, eurostat(sardinia=310), YEARS).passed


# Municipality 001002 moved from ITC12 to ITC11; Eurostat counts it in ITC12 until 2025.
MOVE = Transfer("B", ("001002",), "ITC12", "ITC11", 2025)


def test_listed_transfer_is_moved_before_comparing():
    # The pipeline has B (400 people) in Torino; Eurostat still in ITC12.
    values = eurostat(torino=600)
    result = check_eurostat_provinces(table(), UNITS, values, YEARS, [MOVE])
    assert result.passed
    [adjustment] = [d["adjustment"] for d in result.details if "adjustment" in d]
    assert adjustment == {
        "transfer": "B",
        "from": "ITC12",
        "to": "ITC11",
        "year": 2025,
        "people_moved": 400,
    }
    # Without the listed transfer, the gap fails.
    assert not check_eurostat_provinces(table(), UNITS, values, YEARS, []).passed


def test_listed_transfer_that_eurostat_back_casts_fails():
    # Eurostat already counts B in Torino: moving it again opens a gap.
    result = check_eurostat_provinces(table(), UNITS, eurostat(), YEARS, [MOVE])
    assert not result.passed


def test_transfer_after_its_last_year_is_not_adjusted():
    late = Transfer("B", ("001002",), "ITC12", "ITC11", 2024)
    assert check_eurostat_provinces(table(), UNITS, eurostat(), YEARS, [late]).passed


def eurostat_client(torino_2021: int) -> ThrottledClient:
    """A fake Eurostat with Torino (ITC11) in the miniature's years: 3,000 in 2018 and 2019."""
    years = ["2018", "2019", "2020", "2021"]
    body = {
        "id": ["freq", "geo", "time"],
        "size": [1, 1, len(years)],
        "dimension": {
            "freq": {"category": {"index": {"A": 0}}},
            "geo": {"category": {"index": {"ITC11": 0}}},
            "time": {"category": {"index": {y: i for i, y in enumerate(years)}}},
        },
        "value": {"0": 3000, "1": 3000, "3": torino_2021},  # no 2020, like the miniature
        "updated": "2026-11-19",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == DATA_URL
        return httpx.Response(200, json=body)

    return ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


def test_validate_writes_the_report_and_fails_on_a_difference(interim, tmp_path):  # noqa: F811
    harmonise(make_adapter(interim), interim)
    # The miniature has 3,000 people in Torino in 2021; Eurostat says 2,900.
    with pytest.raises(ValidationError, match="FAIL eurostat_provinces"):
        validate(eurostat_client(2900), tmp_path / "raw", interim, adapter=make_adapter(interim))
    report = json.loads((interim / REPORT).read_text(encoding="utf-8"))
    assert report["passed"] is False
    failing = next(c for c in report["checks"] if c["name"] == "eurostat_provinces")
    assert [(d["year"], d["population"], d["eurostat"]) for d in failing["details"]] == [
        (2021, 3000, 2900)
    ]
    assert report["not_compared_with_eurostat"] == []


def test_validate_passes_when_everything_agrees(interim, tmp_path):  # noqa: F811
    harmonise(make_adapter(interim), interim)
    report = validate(
        eurostat_client(3000), tmp_path / "raw", interim, adapter=make_adapter(interim)
    )
    assert report.passed
    assert report.eurostat_years == "2002-2021"

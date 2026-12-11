"""Tests for the census and registry corrections' break flags (ADR 0035, 0036)."""

import pandas as pd

from popmap.corrections import mark_correction_breaks


def rows(values: dict[tuple[str, str], int], flags: str = "") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "unit_id": [unit for unit, _ in values],
            "ref_date": [date for _, date in values],
            "population": list(values.values()),
            "flags": flags,
        }
    )


TABLE = rows(
    {
        ("a", "2020-01-01"): 1000,
        ("a", "2021-01-01"): 1020,
        ("b", "2020-01-01"): 1000,
        ("b", "2021-01-01"): 995,
    }
)


def test_a_correction_of_one_percent_of_the_start_is_a_break():
    corrections = rows({("a", "2021-01-01"): 10, ("b", "2021-01-01"): -9})
    marked = mark_correction_breaks(TABLE, corrections)
    assert marked["flags"].tolist() == ["", "break", "", ""]


def test_the_break_joins_existing_flags_and_negative_corrections_count():
    table = TABLE.assign(flags="estimate")
    marked = mark_correction_breaks(table, rows({("b", "2021-01-01"): -15}))
    assert marked["flags"].tolist() == ["estimate", "estimate", "estimate", "break;estimate"]


def test_corrections_on_the_first_date_or_an_unknown_date_mark_nothing():
    corrections = rows({("a", "2020-01-01"): 500, ("a", "2022-01-01"): 500})
    assert mark_correction_breaks(TABLE, corrections)["flags"].tolist() == [""] * 4

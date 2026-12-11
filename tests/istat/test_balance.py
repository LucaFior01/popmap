"""Tests for the demographic balance reader (ADR 0036), on real excerpts of ISTAT's files."""

from pathlib import Path

import pytest

from popmap.istat.balance import BalanceFormatError, parse_balance_csv

FIXTURES = Path(__file__).parent / "fixtures"


def excerpt(year: int) -> str:
    return (FIXTURES / f"P2_{year}_excerpt.csv").read_text(encoding="utf-8-sig")


def test_final_year_has_the_census_and_registry_correction():
    balance = parse_balance_csv(excerpt(2024), 2024)
    assert not balance.is_provisional
    rows = balance.table.set_index("municipality_code")
    # Mappano, 2024: 7,298 on 1 January, -28 over the year of which 0 corrections.
    assert rows.loc["001316"].to_dict() == {"start": 7298, "end": 7270, "correction": 0}
    assert list(balance.table.columns) == ["municipality_code", "start", "end", "correction"]
    assert (balance.table["start"] > 0).all()


def test_provisional_year_has_no_correction_yet():
    balance = parse_balance_csv(excerpt(2025), 2025)
    assert balance.is_provisional
    assert (balance.table["correction"] == 0).all()
    assert len(balance.table) == 2  # the note line at the end is not a municipality


def test_wrong_year_is_refused():
    with pytest.raises(BalanceFormatError, match="2023"):
        parse_balance_csv(excerpt(2024), 2023)


def test_a_balance_that_does_not_add_up_is_refused():
    text = excerpt(2024)
    lines = text.splitlines()
    cells = lines[2].split(";")
    cells[-6] = str(int(cells[-6]) + 1)  # change the total's end population (column list below)
    broken = "\n".join([*lines[:2], ";".join(cells), *lines[3:]])
    header = lines[1].split(";")
    assert (
        header[len(cells) - 6].strip('"').startswith("Popolazione censita al 31 dicembre - Totale")
    )
    with pytest.raises(BalanceFormatError, match="does not add up"):
        parse_balance_csv(broken, 2024)

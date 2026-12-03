"""Tests for the POSAS reader, on real excerpts (Torino and Zungri) of two layouts.

2026 has 6 columns; 2019-2025 have 20, with marital status (see the module docstring).
"""

import io
import zipfile
from pathlib import Path

import pytest

from popmap.istat.posas import PosasFormatError, parse_posas_csv, read_posas_zip

EXCERPT = Path(__file__).parent / "fixtures" / "POSAS_2026_excerpt.csv"
EXCERPT_2025 = Path(__file__).parent / "fixtures" / "POSAS_2025_excerpt.csv"


def excerpt_text() -> str:
    return EXCERPT.read_bytes().decode("utf-8-sig")


def test_reads_municipal_totals():
    result = parse_posas_csv(excerpt_text(), 2026)
    assert result.table.to_dict("records") == [
        {"municipality_code": "001272", "municipality_name": "Torino", "population": 855654},
        {"municipality_code": "102050", "municipality_name": "Zungri", "population": 1793},
    ]


def test_reads_the_wider_layout_with_marital_status():
    result = parse_posas_csv(EXCERPT_2025.read_bytes().decode("utf-8-sig"), 2025)
    assert dict(
        zip(result.table["municipality_code"], result.table["population"], strict=True)
    ) == {
        "001272": 853196,
        "102050": 1817,
    }
    assert not result.is_estimate
    assert result.notes == []


def test_order_by_name_differs_from_order_by_code():
    # The real file is sorted by municipality name, not code. Put Zungri (102050)
    # before Torino (001272) to make sure the consistency checks align on the code.
    lines = excerpt_text().splitlines()
    torino = [line for line in lines if line.startswith('"001272"')]
    zungri = [line for line in lines if line.startswith('"102050"')]
    reordered = lines[:2] + zungri + torino + lines[-1:]
    codes = parse_posas_csv("\n".join(reordered), 2026).table["municipality_code"]
    assert list(codes) == ["102050", "001272"]


def test_columns_and_types():
    table = parse_posas_csv(excerpt_text(), 2026).table
    assert list(table.columns) == ["municipality_code", "municipality_name", "population"]
    assert table["population"].dtype == "int64"


def test_year_estimate_flag_notes_and_reference_date():
    result = parse_posas_csv(excerpt_text(), 2026)
    assert result.year == 2026
    assert result.ref_date == "2026-01-01"
    assert result.is_estimate  # the title ends in "(stima)"
    assert result.notes == ["Nota: lo stato civile è in corso di validazione."]


def test_title_without_stima_is_not_an_estimate():
    text = excerpt_text().replace(" (stima)", "")
    assert not parse_posas_csv(text, 2026).is_estimate


def test_reads_from_the_zip(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("POSAS_2026_it_Comuni.csv", EXCERPT.read_bytes())
    assert len(read_posas_zip(buffer.getvalue(), 2026).table) == 2


def test_wrong_year_is_refused():
    with pytest.raises(PosasFormatError, match="Expected the file for 2025"):
        parse_posas_csv(excerpt_text(), 2025)


def test_changed_header_is_refused():
    text = excerpt_text().replace('"Totale femmine"', '"Femmine"')
    with pytest.raises(PosasFormatError, match="Totale femmine"):
        parse_posas_csv(text, 2026)


def test_ages_not_adding_up_to_total_are_refused():
    # Torino, age 0: change the counts so the row stays internally consistent
    # (males + females = total) but the ages no longer add up to the 999 row.
    lines = excerpt_text().splitlines()
    i = next(i for i, line in enumerate(lines) if line.startswith('"001272";"Torino";0;'))
    lines[i] = '"001272";"Torino";0;1;1;2'
    with pytest.raises(PosasFormatError, match="001272"):
        parse_posas_csv("\n".join(lines), 2026)


def test_missing_age_row_is_refused():
    lines = [line for line in excerpt_text().splitlines() if '"Zungri";57;' not in line]
    with pytest.raises(PosasFormatError, match="102050"):
        parse_posas_csv("\n".join(lines), 2026)


def test_males_plus_females_must_equal_total():
    text = excerpt_text().replace('"Zungri";999;905;888;1793', '"Zungri";999;905;888;1794')
    with pytest.raises(PosasFormatError, match="males \\+ females"):
        parse_posas_csv(text, 2026)


def test_stray_line_in_the_middle_is_refused():
    lines = excerpt_text().splitlines()
    lines.insert(10, "something unexpected")
    with pytest.raises(PosasFormatError, match="Line 11"):
        parse_posas_csv("\n".join(lines), 2026)

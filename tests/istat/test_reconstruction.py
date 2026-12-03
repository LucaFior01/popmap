"""Tests for the reconstruction reader, on two real files: Agliè (001001) and Mappano (001316)."""

import io
import zipfile
from pathlib import Path

import pytest

from popmap.istat.reconstruction import (
    ReconstructionFormatError,
    parse_municipality_csv,
    read_reconstruction_zip,
)

FIXTURES = Path(__file__).parent / "fixtures"
AGLIE = FIXTURES / "PopolazioneEta-SingolaArea-Comune_001001-Aglie.csv"
MAPPANO = FIXTURES / "PopolazioneEta-SingolaArea-Comune_001316-Mappano.csv"
# Names as they appear inside the real zip.
AGLIE_NAME = "PopolazioneEta-SingolaArea-Comune_001001-Agliè.csv"
MAPPANO_NAME = "PopolazioneEta-SingolaArea-Comune_001316-Mappano.csv"


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text.encode("utf-8"))
    return buffer.getvalue()


def aglie() -> str:
    return AGLIE.read_text(encoding="utf-8")


def test_reads_all_citizens_totals_for_every_year():
    table = parse_municipality_csv(aglie(), AGLIE_NAME)
    assert list(table.columns) == ["municipality_code", "municipality_name", "year", "population"]
    assert list(table["year"]) == list(range(2002, 2020))
    by_year = dict(zip(table["year"], table["population"], strict=True))
    # Values from the file's first 'Totale' row; later blocks (males, Italians, ...) differ.
    assert by_year[2002] == 2557
    assert by_year[2019] == 2634
    assert set(table["municipality_name"]) == {"Agliè"}
    assert table["population"].dtype == "int64"


def test_zip_combines_municipalities_sorted_by_code_and_year():
    content = make_zip({MAPPANO_NAME: MAPPANO.read_text(encoding="utf-8"), AGLIE_NAME: aglie()})
    table = read_reconstruction_zip(content)
    assert len(table) == 2 * 18
    assert list(table["municipality_code"].unique()) == ["001001", "001316"]
    mappano = table[table["municipality_code"] == "001316"].set_index("year")["population"]
    # Mappano was created in 2017; before that its people are counted in its four parents.
    assert (mappano.loc[2002:2016] == 0).all()
    assert mappano[2017] == 7101


def test_code_in_title_must_match_file_name():
    with pytest.raises(ReconstructionFormatError, match="file name"):
        parse_municipality_csv(aglie(), MAPPANO_NAME)


def test_ages_must_add_up_to_total():
    lines = aglie().splitlines()
    lines[6] = "0;19" + lines[6][len("0;18") :]  # age 0 in 2002: 18 -> 19
    with pytest.raises(ReconstructionFormatError, match=r"\[2002\]"):
        parse_municipality_csv("\n".join(lines), AGLIE_NAME)


def test_missing_age_row_is_refused():
    lines = [line for line in aglie().splitlines() if not line.startswith("57;")]
    with pytest.raises(ReconstructionFormatError, match="age rows"):
        parse_municipality_csv("\n".join(lines), AGLIE_NAME)


def test_files_covering_different_years_are_refused():
    shorter = aglie().replace(";2019", "", 1)  # drop 2019 from the first header only
    lines = shorter.splitlines()
    for i in range(6, 108):  # and the 2019 value from the first block's rows
        lines[i] = lines[i].rsplit(";", 1)[0]
    content = make_zip(
        {AGLIE_NAME: "\n".join(lines), MAPPANO_NAME: MAPPANO.read_text(encoding="utf-8")}
    )
    with pytest.raises(ReconstructionFormatError, match="covers"):
        read_reconstruction_zip(content)


def test_same_municipality_twice_is_refused():
    content = make_zip({AGLIE_NAME: aglie(), "copy/" + AGLIE_NAME: aglie()})
    with pytest.raises(ReconstructionFormatError, match="more than one file"):
        read_reconstruction_zip(content)

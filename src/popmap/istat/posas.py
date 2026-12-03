"""Read ISTAT's yearly POSAS file: resident population on 1 January by municipality.

POSAS ("popolazione per sesso, età e stato civile") is published from 2019 on,
one zip per year (ADR 0002). Layout of the CSV inside, checked on every file
from 2019 to 2026:

- UTF-8 with a byte-order mark, semicolon-separated, codes and names quoted.
- Line 1: a title, for example "Popolazione residente per età, sesso e stato
  civile al 1° gennaio 2025". "(stima)" at the end marks a provisional
  estimate (2026).
- Line 2: the header. It starts "Codice comune";"Comune";"Età" and contains
  "Totale maschi", "Totale femmine" and "Totale". 2019-2025 also have 14
  marital-status columns (some empty); 2026 has none, because marital status
  was still being validated. Columns are therefore found by name.
- One row per municipality and single year of age 0 to 100, plus a row with
  age 999 that holds the municipality's total.
- Optional note lines at the end ("Nota: ...").

Only the total is kept. The age rows are still read, because checking that
they add up to the total row is a cheap test that the file was understood.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass

import pandas as pd

FIRST_COLUMNS = ["Codice comune", "Comune", "Età"]
# The columns kept, found by name, and their short names in this module.
NEEDED_COLUMNS = {
    "Codice comune": "code",
    "Comune": "name",
    "Età": "age",
    "Totale maschi": "males",
    "Totale femmine": "females",
    "Totale": "total",
}
TOTAL_AGE = 999  # the age code ISTAT uses for the all-ages row
AGES = set(range(0, 101))
TITLE = re.compile(r"al 1° gennaio (\d{4})(\s*\(stima\))?")


class PosasFormatError(ValueError):
    """The file does not have the layout described in this module's docstring."""


@dataclass(frozen=True)
class PosasYear:
    """The municipal totals from one POSAS file.

    `table` has one row per municipality and the columns:
    `municipality_code` (str, 6 digits), `municipality_name` (str),
    `population` (int64).
    """

    year: int
    is_estimate: bool  # True when the title says "(stima)"
    notes: list[str]  # free-text notes at the end of the file
    table: pd.DataFrame

    @property
    def ref_date(self) -> str:
        """The reference date of every value in the file."""
        return f"{self.year}-01-01"


def read_posas_zip(content: bytes, expected_year: int) -> PosasYear:
    """Read the single CSV inside a POSAS zip (see `parse_posas_csv`)."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(names) != 1:
            raise PosasFormatError(f"Expected one CSV in the POSAS zip, found {names}")
        text = archive.read(names[0]).decode("utf-8-sig")
    return parse_posas_csv(text, expected_year)


def parse_posas_csv(text: str, expected_year: int) -> PosasYear:
    """Parse the text of a POSAS CSV and check that it is internally consistent.

    Raises `PosasFormatError` if the title, header or rows are not as
    expected, if the file is for another year, or if any municipality's
    ages do not add up to its total.
    """
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    if len(rows) < 3:
        raise PosasFormatError("The POSAS file has fewer than three lines.")

    title = rows[0][0] if rows[0] else ""
    title_match = TITLE.search(title)
    if title_match is None:
        raise PosasFormatError(f"Unexpected title line: {title!r}")
    year = int(title_match.group(1))
    if year != expected_year:
        raise PosasFormatError(f"Expected the file for {expected_year}, the title says {year}")

    header = rows[1]
    missing = [column for column in NEEDED_COLUMNS if header.count(column) != 1]
    if header[:3] != FIRST_COLUMNS or missing:
        raise PosasFormatError(f"Unexpected header {header}; missing or repeated: {missing}")

    data: list[list[str]] = []
    notes: list[str] = []
    for line_number, row in enumerate(rows[2:], start=3):
        if not row:
            continue
        if len(row) == len(header) and not notes:
            data.append(row)
        elif len(row) == 1 and row[0].startswith("Nota"):
            notes.append(row[0])
        else:
            raise PosasFormatError(f"Line {line_number} is not a data row or a note: {row}")

    table = pd.DataFrame(data, columns=header)[list(NEEDED_COLUMNS)].rename(columns=NEEDED_COLUMNS)
    for column in ["age", "males", "females", "total"]:
        table[column] = table[column].astype("int64")

    _check(table)

    totals = table[table["age"] == TOTAL_AGE]
    result = pd.DataFrame(
        {
            "municipality_code": totals["code"],
            "municipality_name": totals["name"],
            "population": totals["total"],
        }
    ).reset_index(drop=True)
    return PosasYear(
        year=year,
        is_estimate=title_match.group(2) is not None,
        notes=notes,
        table=result,
    )


def _check(table: pd.DataFrame) -> None:
    """Raise `PosasFormatError` unless every row and municipality is consistent."""
    bad_codes = table.loc[~table["code"].str.fullmatch(r"\d{6}"), "code"].unique()
    if len(bad_codes):
        raise PosasFormatError(f"Municipality codes that are not 6 digits: {list(bad_codes)[:5]}")

    if not (table["males"] + table["females"] == table["total"]).all():
        raise PosasFormatError("Some rows have males + females different from the total.")

    expected_ages = AGES | {TOTAL_AGE}
    ages_by_code = table.groupby("code")["age"].apply(set)
    wrong_ages = ages_by_code[ages_by_code.apply(lambda ages: ages != expected_ages)]
    if len(wrong_ages):
        raise PosasFormatError(
            f"Municipalities without exactly one row per age 0-100 plus a total row: "
            f"{list(wrong_ages.index)[:5]}"
        )
    if table.duplicated(["code", "age"]).any():
        raise PosasFormatError("Some municipality has two rows for the same age.")

    is_total = table["age"] == TOTAL_AGE
    sum_of_ages = table[~is_total].groupby("code")["total"].sum()
    # Align on the code: the file is sorted by name, groupby sorts by code.
    stated_total = table[is_total].set_index("code")["total"].reindex(sum_of_ages.index)
    mismatch = sum_of_ages[sum_of_ages != stated_total]
    if len(mismatch):
        raise PosasFormatError(
            f"Ages do not add up to the total row for: {list(mismatch.index)[:5]}"
        )

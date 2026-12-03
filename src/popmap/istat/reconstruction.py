"""Read ISTAT's intercensal reconstruction: population on 1 January 2002-2019.

After the 2011 and 2018-2019 censuses ISTAT revised the yearly municipal
population back to 2002, so that the series joins the permanent census
without a jump. The result is published as one zip with one CSV per
municipality (ADR 0007). Layout, identical in all 7,914 files (checked 4
December 2026):

    line 1   "Popolazione per età, vista per singola area - Comune: 001001 - Agliè"
    line 2   (blank)
    line 3   "Ricostruzione della popolazione intercensuaria - Popolazione al 1° gennaio per età"
    line 4   "Tutte le cittadinanze - Comune: Agliè"
    line 5   Età/Anno;2002;2003;...;2019
    line 6   Età;Totale
    lines 7-107   one row per age: 0;18;17;... up to "100 e oltre";...
    line 108 Totale;2557;2538;...
    ...then the same for males and females, and again for Italian and for
    foreign citizens, which are not needed.

Only the first block (all citizens, both sexes) is read. Its age rows are
checked against its `Totale` row.

All files use one municipality list, not each year's own list (ADR 0002):
Mappano, created in 2017, has a file with zeros before then. That list is
exactly the 1 January 2020 one: its 7,914 codes are the same set as in the
POSAS 2020 file (checked on the first full run, 4 December 2026). The
crosswalk (ADR 0005) therefore maps all reconstruction years from the
1 January 2020 list to the reference geography in one go.

Its 2019 national total (59,816,673) equals the POSAS 2019 total, although
POSAS 2019 uses the 7,954 municipalities of 1 January 2019.
"""

import io
import re
import zipfile

import pandas as pd

TITLE = re.compile(r'"Popolazione per età, vista per singola area - Comune: (\d{6}) - (.+)"')
FILE_NAME = re.compile(r"Comune_(\d{6})-[^/]*\.csv$")
AGE_LABELS = [str(age) for age in range(100)] + ["100 e oltre"]
FIRST_BLOCK = '"Tutte le cittadinanze - Comune: '


class ReconstructionFormatError(ValueError):
    """A file does not have the layout described in this module's docstring."""


def read_reconstruction_zip(content: bytes) -> pd.DataFrame:
    """Read every municipality's total population for every year in the zip.

    Returns one row per municipality and year, with the columns
    `municipality_code` (str, 6 digits), `municipality_name` (str),
    `year` (int64) and `population` (int64), sorted by code and year.
    Raises `ReconstructionFormatError` if any file deviates from the layout,
    if files disagree on the years covered, or if a code appears twice.
    """
    frames: list[pd.DataFrame] = []
    years_seen: list[int] | None = None
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not names:
            raise ReconstructionFormatError("The reconstruction zip contains no CSV files.")
        for name in names:
            frame = parse_municipality_csv(archive.read(name).decode("utf-8-sig"), name)
            years = sorted(frame["year"])
            if years_seen is None:
                years_seen = years
            elif years != years_seen:
                raise ReconstructionFormatError(
                    f"{name} covers {years[0]}-{years[-1]}, other files "
                    f"{years_seen[0]}-{years_seen[-1]}."
                )
            frames.append(frame)

    table = pd.concat(frames, ignore_index=True)
    duplicated = table.loc[table.duplicated(["municipality_code", "year"]), "municipality_code"]
    if len(duplicated):
        raise ReconstructionFormatError(
            f"Municipality codes in more than one file: {sorted(set(duplicated))[:5]}"
        )
    return table.sort_values(["municipality_code", "year"], ignore_index=True)


def parse_municipality_csv(text: str, file_name: str) -> pd.DataFrame:
    """Read the all-citizens total for every year from one municipality's CSV.

    Returns the same columns as `read_reconstruction_zip`. `file_name` is
    used to cross-check the municipality code and in error messages.
    """
    lines = text.splitlines()

    title = TITLE.fullmatch(lines[0]) if lines else None
    if title is None:
        raise ReconstructionFormatError(f"{file_name}: unexpected title line {lines[:1]}")
    code, name = title.group(1), title.group(2)
    name_match = FILE_NAME.search(file_name)
    if name_match is None or name_match.group(1) != code:
        raise ReconstructionFormatError(
            f"{file_name}: the title says municipality {code}, the file name does not."
        )

    # Find the first block by its label rather than by line number.
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith(FIRST_BLOCK))
    except StopIteration:
        raise ReconstructionFormatError(f"{file_name}: no 'Tutte le cittadinanze' block.") from None
    header = lines[start + 1].split(";")
    if header[0] != "Età/Anno" or lines[start + 2] != "Età;Totale":
        raise ReconstructionFormatError(f"{file_name}: unexpected block header {header[:3]}")
    years = [int(year) for year in header[1:]]
    if years != list(range(years[0], years[0] + len(years))):
        raise ReconstructionFormatError(f"{file_name}: years are not consecutive: {years}")

    age_rows = [line.split(";") for line in lines[start + 3 : start + 3 + len(AGE_LABELS)]]
    if [row[0] for row in age_rows] != AGE_LABELS:
        raise ReconstructionFormatError(f"{file_name}: age rows are not 0 to '100 e oltre'.")
    total_row = lines[start + 3 + len(AGE_LABELS)].split(";")
    if total_row[0] != "Totale":
        raise ReconstructionFormatError(f"{file_name}: no 'Totale' row after the ages.")

    width = len(years) + 1
    if any(len(row) != width for row in [*age_rows, total_row]):
        raise ReconstructionFormatError(f"{file_name}: rows with the wrong number of columns.")
    totals = [int(value) for value in total_row[1:]]
    sums = [sum(int(row[i]) for row in age_rows) for i in range(1, width)]
    if totals != sums:
        wrong = [year for year, a, b in zip(years, totals, sums, strict=True) if a != b]
        raise ReconstructionFormatError(
            f"{file_name}: ages do not add up to the 'Totale' row in {wrong}."
        )

    return pd.DataFrame(
        {
            "municipality_code": code,
            "municipality_name": name,
            "year": pd.Series(years, dtype="int64"),
            "population": pd.Series(totals, dtype="int64"),
        }
    )

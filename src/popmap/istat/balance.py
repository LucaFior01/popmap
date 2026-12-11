"""Read ISTAT's yearly demographic balance by municipality (ADR 0036).

The balance ("bilancio demografico", file `P2_<YYYY>_it_Comuni.zip` on
demo.istat.it) splits a municipality's change over year Y, from 1 January Y
to 31 December Y, into births, deaths, moves between municipalities, moves
abroad, territorial changes and, from the permanent census on, an
"Aggiustamento statistico": the people added or removed when the year's
census count and the registry clean-ups ("altri motivi") are applied. It is
that last column the map can take out of the change (ADR 0036).

Layout, checked on every file from 2019 to 2025 (11 December 2026):

- UTF-8 with a byte-order mark, semicolon-separated, codes and names quoted.
- Line 1: a title, "Bilancio demografico e popolazione residente al 31
  dicembre <YYYY>".
- Line 2: the header. Columns come in three blocks, males, females and
  total, each named "<item> - Maschi", "- Femmine", "- Totale". Only the
  total block is read, by name.
- One row per municipality, then note lines.

Two layouts occur:

- **Final years (2019-2024)**: "Aggiustamento statistico - Totale",
  "Saldo totale - Totale" and "Popolazione censita al 31 dicembre - Totale".
- **The provisional latest year (2025)**: no adjustment yet, the end figure
  is "Popolazione al 31 dicembre - Totale" (computed, not counted), and the
  rows end with "p". Its correction is 0: the census of that year has not
  been applied yet, and ISTAT's next 1 January figure is computed the same way.

Each row is checked: the start population plus the total change equals the
end population, and in final years the total change is the sum of its parts.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass

import pandas as pd

TITLE = re.compile(r"al 31 dicembre (\d{4})")
CODE = re.compile(r"\d{6}")

START = "Popolazione censita al 1° gennaio - Totale"
END_FINAL = "Popolazione censita al 31 dicembre - Totale"
END_PROVISIONAL = "Popolazione al 31 dicembre - Totale"
ADJUSTMENT = "Aggiustamento statistico - Totale"
TOTAL_CHANGE = "Saldo totale - Totale"
# The parts of "Saldo totale" in a final year, apart from the adjustment.
PARTS = [
    "Saldo naturale - Totale",
    "Saldo migratorio interno - Totale",
    "Saldo migratorio con l'estero - Totale",
    "Unità in più/meno dovute a variazioni territoriali - Totale",
]


class BalanceFormatError(ValueError):
    """The file does not have the layout described in this module's docstring."""


@dataclass(frozen=True)
class BalanceYear:
    """One year's balance by municipality.

    `table` has one row per municipality and the columns
    `municipality_code` (str, 6 digits), `start` (population on 1 January),
    `end` (on 31 December), `correction` (census and registry corrections in
    the year, 0 when provisional), all int64 apart from the code.
    """

    year: int
    is_provisional: bool
    table: pd.DataFrame


def read_balance_zip(content: bytes, expected_year: int) -> BalanceYear:
    """Read the single CSV inside a balance zip (see `parse_balance_csv`)."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(names) != 1:
            raise BalanceFormatError(f"Expected one CSV in the balance zip, found {names}")
        text = archive.read(names[0]).decode("utf-8-sig")
    return parse_balance_csv(text, expected_year)


def _integer(value: str, where: str) -> int:
    try:
        return int(value.strip())
    except ValueError as error:
        raise BalanceFormatError(f"Not a whole number in {where}: {value!r}") from error


def parse_balance_csv(text: str, expected_year: int) -> BalanceYear:
    """Read one balance CSV and check every row adds up."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    if len(rows) < 3:
        raise BalanceFormatError("The balance file has fewer than three lines")
    title = TITLE.search(rows[0][0] if rows[0] else "")
    if title is None or int(title.group(1)) != expected_year:
        raise BalanceFormatError(f"Expected a balance for {expected_year}, title is {rows[0]}")
    header = rows[1]
    position = {name: i for i, name in enumerate(header)}
    provisional = END_FINAL not in position
    end_column = END_PROVISIONAL if provisional else END_FINAL
    needed = [START, end_column] + ([] if provisional else [ADJUSTMENT, TOTAL_CHANGE, *PARTS])
    missing = [name for name in needed if name not in position]
    if "Codice comune" not in position or missing:
        raise BalanceFormatError(f"Balance header lacks {missing or ['Codice comune']}")

    records = []
    for row in rows[2:]:
        if not row or not CODE.fullmatch(row[position["Codice comune"]].strip()):
            continue  # notes at the end of the file
        code = row[position["Codice comune"]].strip()
        value = {name: _integer(row[position[name]], f"{code} {name}") for name in needed}
        start, end = value[START], value[end_column]
        correction = 0 if provisional else value[ADJUSTMENT]
        if not provisional:
            parts = sum(value[name] for name in PARTS) + correction
            if parts != value[TOTAL_CHANGE] or start + value[TOTAL_CHANGE] != end:
                raise BalanceFormatError(
                    f"The balance of {code} in {expected_year} does not add up"
                )
        records.append(
            {"municipality_code": code, "start": start, "end": end, "correction": correction}
        )
    if not records:
        raise BalanceFormatError(f"No municipality rows in the {expected_year} balance")
    table = pd.DataFrame(records).astype({"start": "int64", "end": "int64", "correction": "int64"})
    if table["municipality_code"].duplicated().any():
        raise BalanceFormatError(f"A municipality appears twice in the {expected_year} balance")
    return BalanceYear(year=expected_year, is_provisional=provisional, table=table)

"""Yearly population 1982-2001 from ISTAT's intercensal reconstructions (ADR 0016).

Between two censuses ISTAT rebuilds the population of every municipality on
1 January of each year, so that the yearly figures lead from one census
count to the next. Two such reconstructions cover the gap between the
census years and the yearly series that starts in 2002:

- **1982-1991**, from the file `RICOSTRUZIONE_1982_1991_TUTTO.zip` linked
  from demo.istat.it (one CSV per province of the time, by age and sex).
  Its municipalities are those of the 1981 census: the 8,100 of the 1991
  census minus 14 created during the decade, whose people the file counts
  in the municipalities they were carved from (`NOT_RECONSTRUCTED`).
  Codes are those of the 95 provinces of the time.
- **1992-2001**, from the SDMX dataflow `164_305_DF_DCIS_RICPOPRES2001_23`.
  Its 8,100 municipalities are those of the 2001 census, less Fonte Nuova,
  created a week before it; codes are those of the 103 provinces. A
  municipality created during the decade has 0 until its first year, and
  municipalities that merged during it are given as the merged one.

Each period is on one municipality list, the list in force at the end of
`list_date`, which the crosswalk maps onto the reference geography like
any other.

ISTAT's SDMX service has the same dataflow for 1982-1991
(`164_279_DF_DCIS_RICPOPRES1991_23`), with the same numbers, but on a list
that mixes codes from different dates (the 103-province codes of 1995 for
municipalities that were merged by then); the demo.istat.it file is on one
dated list, so it is the one used.

The figures cannot change, and both sources are slow or large, so they are
downloaded once by `popmap fetch-intercensal` and kept in the repository as
two small CSV tables, like the census table (ADR 0014).
"""

import csv
import io
import json
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from popmap.http import ThrottledClient
from popmap.istat import demo_site
from popmap.raw_cache import DownloadRecord, sha256_hex, utc_now_iso

SDMX_DATA_URL = "https://esploradati.istat.it/SDMXWS/rest/data"
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
FLOW_1992_2001 = "164_305_DF_DCIS_RICPOPRES2001_23"
# FREQ.REF_AREA.DATA_TYPE.AGE.SEX: every area, population on 1 January, all
# ages, both sexes. No startPeriod/endPeriod: requests with them can hang (ADR 0014).
KEY_1992_2001 = "A..JAN.TOTAL.9"
COUNTRY_AREA = "IT"

# In the demo.istat.it files, age "99" is the total of all ages (85 is "85 and
# over") and sex "T" is both sexes.
TOTAL_AGE = "99"
BOTH_SEXES = "T"
ITALY_ROW = ("Totale", "000")  # the national row of the "aggregazioni" file


@dataclass(frozen=True)
class Period:
    """One reconstruction: its years, the municipality list it is on, and its files."""

    name: str
    years: tuple[int, ...]
    list_date: str  # the list in force at the end of this day (ISO)
    table: str  # file name of the kept table in `INTERCENSAL_DIR`


PERIOD_1982_1991 = Period(
    name="1982-1991",
    years=tuple(range(1982, 1992)),
    # The 1991 census day. SITUAS's events start in December 1991, so every
    # code of the 1991 census is still in force on that day.
    list_date="1991-10-20",
    table="istat_reconstruction_1982_1991.csv",
)
PERIOD_1992_2001 = Period(
    name="1992-2001",
    # The dataflow also has "1991", which is the census count of 20 October
    # 1991 (it equals the census table exactly), not 1 January: left out.
    years=tuple(range(1992, 2002)),
    # The day before Fonte Nuova (058122) was created, on 15 October 2001.
    list_date="2001-10-14",
    table="istat_reconstruction_1992_2001.csv",
)
PERIODS = (PERIOD_1982_1991, PERIOD_1992_2001)
FIRST_YEAR = PERIOD_1982_1991.years[0]

# Municipalities on the 1991 census list that the 1982-1991 reconstruction
# does not have, with their names today: they were created between the 1981
# and 1991 censuses, and the file counts their people in the municipalities
# they came from. They get 0, as Mappano does before 2017 (ADR 0005), so
# their province still has a total. That their people land in the right
# province is checked by the validation step's census join (ADR 0016).
NOT_RECONSTRUCTED = {
    "058119": "San Cesareo",
    "063092": "Massa di Somma",
    "065158": "Bellizzi",
    "083108": "Torrenova",
    "087058": "Ragalna",
    "090087": "Santa Maria Coghinas",
    "090088": "Erula",
    "090089": "Stintino",
    "091103": "Cardedu",
    "091104": "Lodine",
    "092105": "Quartucciu",
    "092106": "Castiadas",
    "092107": "Piscinas",
    "092108": "Elmas",
}

INTERCENSAL_DIR = Path("data/intercensal")
SOURCE_FILE = "istat_intercensal_source.json"


class IntercensalFormatError(ValueError):
    """A reconstruction file or response does not look as ADR 0016 describes it."""


def url_1992_2001() -> str:
    """The SDMX request for every area's population on 1 January, 1991-2001."""
    return f"{SDMX_DATA_URL}/{FLOW_1992_2001}/{KEY_1992_2001}"


def parse_1982_1991_zip(content: bytes) -> pd.DataFrame:
    """Read the 1982-1991 zip into `municipality_code`, `year`, `population`.

    Takes the all-ages, both-sexes row of every municipality from the
    per-province CSVs, and checks the municipalities add up to the national
    row of the file of territorial aggregates in every year.
    """
    rows: list[dict[str, str]] = []
    national: dict[int, int] = {}
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()
        provinces = [n for n in names if "_PROVINCIA_" in n and n.endswith(".csv")]
        aggregates = [n for n in names if "AGGREGAZIONI" in n and n.endswith(".csv")]
        if not provinces or len(aggregates) != 1:
            raise IntercensalFormatError(
                f"Expected per-province CSVs and one aggregates CSV in the zip, found {names[:5]}"
            )
        for name in provinces:
            rows += _total_rows(archive.read(name).decode("utf-8-sig"), name)
        for row in _read_semicolon(archive.read(aggregates[0]).decode("utf-8-sig")):
            key = (row["Tipo aggregazione"], row["Codice aggregazione"])
            if key == ITALY_ROW and row["Sesso"] == BOTH_SEXES and row["Età"] == TOTAL_AGE:
                national = {year: int(row[f"Anno {year}"]) for year in PERIOD_1982_1991.years}
    if not national:
        raise IntercensalFormatError("The aggregates file has no total row for Italy.")
    table = pd.DataFrame(
        [
            {
                "municipality_code": row["Codice comune"],
                "year": year,
                "population": int(row[f"Anno {year}"]),
            }
            for row in rows
            for year in PERIOD_1982_1991.years
        ]
    )
    check_table(table, PERIOD_1982_1991)
    check_national_totals(table, pd.Series(national))
    return fill_not_reconstructed(table)


def _read_semicolon(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def _total_rows(text: str, name: str) -> list[dict[str, str]]:
    """The all-ages, both-sexes rows of one per-province CSV."""
    rows = _read_semicolon(text)
    expected = {"Codice comune", "Sesso", "Età"} | {f"Anno {y}" for y in PERIOD_1982_1991.years}
    if not rows or not expected <= set(rows[0]):
        raise IntercensalFormatError(f"{name} lacks columns {sorted(expected - set(rows[0]))}")
    return [row for row in rows if row["Sesso"] == BOTH_SEXES and row["Età"] == TOTAL_AGE]


def parse_1992_2001_csv(text: str) -> pd.DataFrame:
    """Read the 1992-2001 SDMX-CSV response into `municipality_code`, `year`, `population`.

    Keeps municipalities (six-digit codes) and the years of the period, and
    checks every year against ISTAT's figure for Italy in the same response.
    """
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or not {"REF_AREA", "TIME_PERIOD", "OBS_VALUE"} <= set(rows[0]):
        raise IntercensalFormatError("The response has no REF_AREA/TIME_PERIOD/OBS_VALUE rows.")
    table = pd.DataFrame(
        {
            "area": [row["REF_AREA"] for row in rows],
            "year": [int(row["TIME_PERIOD"]) for row in rows],
            "population": [int(row["OBS_VALUE"]) for row in rows],
        }
    )
    table = table[table["year"].isin(PERIOD_1992_2001.years)]
    national = table[table["area"] == COUNTRY_AREA].set_index("year")["population"]
    municipal = table[table["area"].str.fullmatch(r"\d{6}")].rename(
        columns={"area": "municipality_code"}
    )
    check_table(municipal, PERIOD_1992_2001)
    check_national_totals(municipal, national)
    return municipal.sort_values(["year", "municipality_code"], ignore_index=True)


def fill_not_reconstructed(table: pd.DataFrame) -> pd.DataFrame:
    """Give the municipalities of `NOT_RECONSTRUCTED` a 0 in every year of 1982-1991."""
    present = set(table["municipality_code"]) & set(NOT_RECONSTRUCTED)
    if present:
        raise IntercensalFormatError(
            f"The 1982-1991 file now has {sorted(present)}: remove them from NOT_RECONSTRUCTED."
        )
    zeros = pd.DataFrame(
        [
            {"municipality_code": code, "year": year, "population": 0}
            for code in NOT_RECONSTRUCTED
            for year in PERIOD_1982_1991.years
        ]
    )
    return (
        pd.concat([table, zeros], ignore_index=True)
        .astype({"year": "int64", "population": "int64"})
        .sort_values(["year", "municipality_code"], ignore_index=True)
    )


def check_table(table: pd.DataFrame, period: Period) -> None:
    """Every year present, one figure per municipality and year, the same list every year."""
    years = set(table["year"])
    if years != set(period.years):
        raise IntercensalFormatError(
            f"{period.name}: years {sorted(years)}, expected {list(period.years)}."
        )
    if table.duplicated(["municipality_code", "year"]).any():
        raise IntercensalFormatError(f"{period.name}: a municipality has two figures in a year.")
    if (table["population"] < 0).any():
        raise IntercensalFormatError(f"{period.name}: negative population.")
    per_year = table.groupby("year")["municipality_code"].apply(frozenset)
    if per_year.nunique() != 1:
        raise IntercensalFormatError(f"{period.name}: the years list different municipalities.")


def check_national_totals(municipal: pd.DataFrame, national: pd.Series) -> None:
    """The municipalities of each year add up exactly to ISTAT's figure for Italy."""
    sums = municipal.groupby("year")["population"].sum()
    for year in sorted(int(y) for y in sums.index):
        if year not in national.index:
            raise IntercensalFormatError(f"No figure for Italy in {year}.")
        if int(sums[year]) != int(national[year]):
            raise IntercensalFormatError(
                f"{year}: municipalities add up to {int(sums[year]):,}, "
                f"ISTAT's figure for Italy is {int(national[year]):,}."
            )


def write_period(table: pd.DataFrame, period: Period, folder: Path) -> None:
    """Write one period's table: one row per municipality, one column per year."""
    folder.mkdir(parents=True, exist_ok=True)
    wide = table.pivot(index="municipality_code", columns="year", values="population")
    wide.columns = [str(year) for year in wide.columns]
    wide.to_csv(folder / period.table, index_label="municipality_code", lineterminator="\n")


def read_period(period: Period, folder: Path = INTERCENSAL_DIR) -> pd.DataFrame:
    """Read a kept table back, as `municipality_code`, `year`, `population`."""
    wide = pd.read_csv(folder / period.table, dtype={"municipality_code": str})
    table = wide.melt(id_vars="municipality_code", var_name="year", value_name="population")
    table = table.astype({"year": "int64", "population": "int64"})
    check_table(table, period)
    return table


def read_downloads(folder: Path = INTERCENSAL_DIR) -> list[DownloadRecord]:
    """The download records of the kept tables, for the manifest."""
    source = json.loads((folder / SOURCE_FILE).read_text(encoding="utf-8"))
    return [DownloadRecord(**entry["download"]) for entry in source["periods"]]


def _record(url: str, content: bytes) -> DownloadRecord:
    return DownloadRecord(
        url=url, retrieved_at=utc_now_iso(), size_bytes=len(content), sha256=sha256_hex(content)
    )


def fetch_intercensal(
    client: ThrottledClient, folder: Path = INTERCENSAL_DIR
) -> dict[str, pd.DataFrame]:
    """Download both reconstructions, check them and write them to `folder`.

    Three requests: the demo.istat.it page that links the 1982-1991 file
    (the address is read from the page, ADR 0002), the file itself (27 MB),
    and one SDMX request for 1992-2001 (about 10 MB, 26 seconds on
    11 December 2026). Nothing is written unless all three succeed.
    """
    page = client.get(demo_site.RIC82_PAGE_URL).text
    url_82 = demo_site.reconstruction_1982_url(page)
    zip_response = client.get(url_82)
    record_82 = _record(url_82, zip_response.content)
    table_82 = parse_1982_1991_zip(zip_response.content)

    url_92 = url_1992_2001()
    sdmx_response = client.get(url_92, headers={"Accept": SDMX_CSV}, max_attempts=1)
    record_92 = _record(url_92, sdmx_response.content)
    table_92 = parse_1992_2001_csv(sdmx_response.text)

    write_period(table_82, PERIOD_1982_1991, folder)
    write_period(table_92, PERIOD_1992_2001, folder)
    source = {
        "periods": [
            {
                "period": PERIOD_1982_1991.name,
                "page": demo_site.RIC82_PAGE_URL,
                "list_date": PERIOD_1982_1991.list_date,
                "download": asdict(record_82),
            },
            {
                "period": PERIOD_1992_2001.name,
                "dataflow": FLOW_1992_2001,
                "list_date": PERIOD_1992_2001.list_date,
                "download": asdict(record_92),
            },
        ]
    }
    (folder / SOURCE_FILE).write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
    return {PERIOD_1982_1991.name: table_82, PERIOD_1992_2001.name: table_92}

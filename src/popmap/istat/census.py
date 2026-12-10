"""Census populations 1951-2001 on today's municipalities (ADR 0014).

ISTAT's SDMX dataflow `DF_DCSS_POPRES_SERIES_TV_1` ("Resident population -
time series") gives the resident population of every municipality at each
census from 1951, already re-expressed by ISTAT on a recent municipality
list: a municipality created in 2014 by merging five others has a 1951
figure. The pipeline maps that list onto the reference geography with the
same crosswalk as the 2002-2019 reconstruction.

Census figures do not change, and the SDMX service is slow and sometimes
does not answer (ADR 0008), so the table is downloaded once, by
`popmap fetch-census`, and kept in the repository as a small CSV
(`data/census/istat_census.csv`), with a JSON file saying where and when
it came from. `popmap build` reads the CSV and never calls SDMX for it.

Only census years before 2002 are kept: from 1 January 2002 the map uses
the annual series (SPEC section 5.1), and the 2011 census would sit next
to 1 January 2011 on the slider.
"""

import csv
import io
import json
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from popmap.http import ThrottledClient
from popmap.raw_cache import DownloadRecord, sha256_hex, utc_now_iso

CENSUS_FLOW = "DF_DCSS_POPRES_SERIES_TV_1"
# FREQ.REF_AREA.INDICATOR.GENDER.AGE_CLASS.MARITAL_STATUS.CITIZENSHIP.
# AREA_CONTRY_CITIZEN.USUAL_RESID_1Y. REF_AREA is left empty: every area.
CENSUS_KEY = "A..RESPOP_AV.T.TOTAL.ALL.TOTAL.ALL.ALL"
SDMX_DATA_URL = "https://esploradati.istat.it/SDMXWS/rest/data"
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
COUNTRY_AREA = "IT"

# Census day of each census year, from the dataflow's own notes (read
# 10 December 2026). The figures count residents on that day, not on 1 January.
CENSUS_DATES = {
    1951: "1951-11-04",
    1961: "1961-10-15",
    1971: "1971-10-24",
    1981: "1981-10-25",
    1991: "1991-10-20",
    2001: "2001-10-21",
}

# Municipalities that ISTAT gives no figure in early censuses because they
# did not exist yet (ADR 0014). They get 0: ISTAT's national figure for
# those years already adds up without them (checked on every download), so
# 0 moves nobody, and their province still gets a total.
EMPTY_BEFORE_CREATION = {
    "093052": "Vajont: founded in 1971 for people displaced by the 1963 Vajont dam disaster; "
    "no figure for 1951 and 1961.",
}

CENSUS_DIR = Path("data/census")
CENSUS_TABLE = "istat_census.csv"
CENSUS_SOURCE = "istat_census_source.json"


class CensusFormatError(ValueError):
    """The census response or file does not look as ADR 0014 describes it."""


def census_url() -> str:
    """The SDMX request for every area's resident population, every year ISTAT has.

    No `startPeriod`/`endPeriod`: on 10 December 2026 the request without them
    answered in 2.5 minutes, the same request limited to 1951-2011 got no
    answer in 5 minutes. The years not needed are dropped when reading.
    """
    return f"{SDMX_DATA_URL}/{CENSUS_FLOW}/{CENSUS_KEY}"


def parse_census_csv(text: str) -> pd.DataFrame:
    """Read an SDMX-CSV response into `municipality_code`, `year`, `population`.

    Keeps municipalities (six-digit codes) and census years before 2002,
    and checks every census year against ISTAT's own national figure in
    the same response: the municipalities must add up to Italy exactly.
    Municipalities in `EMPTY_BEFORE_CREATION` get 0 where ISTAT has no figure.
    """
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or not {"REF_AREA", "TIME_PERIOD", "OBS_VALUE"} <= set(rows[0]):
        raise CensusFormatError("The census response has no REF_AREA/TIME_PERIOD/OBS_VALUE rows.")
    table = pd.DataFrame(
        {
            "area": [row["REF_AREA"] for row in rows],
            "year": [int(row["TIME_PERIOD"]) for row in rows],
            "population": [int(row["OBS_VALUE"]) for row in rows],
        }
    )
    table = table[table["year"].isin(CENSUS_DATES)]
    national = table[table["area"] == COUNTRY_AREA].set_index("year")["population"]
    municipal = table[table["area"].str.fullmatch(r"\d{6}")].rename(
        columns={"area": "municipality_code"}
    )
    municipal = fill_empty_before_creation(municipal)
    check_census_table(municipal)
    check_national_totals(municipal, national)
    return municipal.sort_values(["year", "municipality_code"], ignore_index=True)


def fill_empty_before_creation(table: pd.DataFrame) -> pd.DataFrame:
    """Give the municipalities of `EMPTY_BEFORE_CREATION` a 0 in the years ISTAT leaves out."""
    present = set(zip(table["municipality_code"], table["year"], strict=True))
    added = [
        {"municipality_code": code, "year": year, "population": 0}
        for code in EMPTY_BEFORE_CREATION
        for year in CENSUS_DATES
        if code in set(table["municipality_code"]) and (code, year) not in present
    ]
    return pd.concat([table, pd.DataFrame(added)], ignore_index=True).astype(
        {"year": "int64", "population": "int64"}
    )


def check_census_table(table: pd.DataFrame) -> None:
    """Every census year present, one figure per municipality and year, the same list each year."""
    years = set(table["year"])
    if years != set(CENSUS_DATES):
        raise CensusFormatError(f"Census years {sorted(years)}, expected {sorted(CENSUS_DATES)}.")
    if table.duplicated(["municipality_code", "year"]).any():
        raise CensusFormatError("A municipality has two figures for one census year.")
    if (table["population"] < 0).any():
        raise CensusFormatError("Negative census population.")
    per_year = table.groupby("year")["municipality_code"].apply(frozenset)
    if per_year.nunique() != 1:
        counts = table.groupby("year").size().to_dict()
        raise CensusFormatError(
            f"Census years list different municipalities {counts}. A municipality that did "
            "not exist yet needs an entry in EMPTY_BEFORE_CREATION, with the reason."
        )


def check_national_totals(municipal: pd.DataFrame, national: pd.Series) -> None:
    """The municipalities of each census year add up to ISTAT's figure for Italy."""
    sums = municipal.groupby("year")["population"].sum()
    for year in CENSUS_DATES:
        if year not in national.index:
            raise CensusFormatError(f"The response has no figure for Italy in {year}.")
        if int(sums[year]) != int(national[year]):
            raise CensusFormatError(
                f"Census {year}: municipalities add up to {int(sums[year]):,}, "
                f"ISTAT's figure for Italy is {int(national[year]):,}."
            )


def write_census(table: pd.DataFrame, record: DownloadRecord, folder: Path) -> None:
    """Write the census table (one row per municipality, one column per year) and its source."""
    folder.mkdir(parents=True, exist_ok=True)
    wide = table.pivot(index="municipality_code", columns="year", values="population")
    wide.columns = [str(year) for year in wide.columns]
    wide.to_csv(folder / CENSUS_TABLE, index_label="municipality_code", lineterminator="\n")
    source = {
        "dataflow": CENSUS_FLOW,
        "census_dates": {str(year): date for year, date in CENSUS_DATES.items()},
        "download": asdict(record),
    }
    (folder / CENSUS_SOURCE).write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")


def read_census(folder: Path) -> tuple[pd.DataFrame, DownloadRecord]:
    """Read the kept census table back, as `municipality_code`, `year`, `population`."""
    wide = pd.read_csv(folder / CENSUS_TABLE, dtype={"municipality_code": str})
    table = wide.melt(id_vars="municipality_code", var_name="year", value_name="population")
    table = table.astype({"year": "int64", "population": "int64"})
    check_census_table(table)
    source = json.loads((folder / CENSUS_SOURCE).read_text(encoding="utf-8"))
    return table, DownloadRecord(**source["download"])


def fetch_census(client: ThrottledClient, folder: Path = CENSUS_DIR) -> pd.DataFrame:
    """Download the census series once, check it and write it to `folder` (`popmap fetch-census`).

    One SDMX request; ISTAT took about 2.5 minutes to answer it on
    10 December 2026. One attempt only, like the cross-check (ADR 0008).
    """
    url = census_url()
    response = client.get(url, headers={"Accept": SDMX_CSV}, max_attempts=1)
    table = parse_census_csv(response.text)
    content = response.content
    record = DownloadRecord(
        url=url, retrieved_at=utc_now_iso(), size_bytes=len(content), sha256=sha256_hex(content)
    )
    write_census(table, record, folder)
    return table

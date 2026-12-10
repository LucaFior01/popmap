"""The UN's World Population Prospects: finding and reading its files (ADR 0021).

WPP's download page is built in the browser from one JSON file,
`downloads.json`, which lists every file with its path. Reading that list
rather than hard-coding a path means a new edition (WPP 2027) or a moved
file is found, or fails loudly, instead of silently using an old file.

Two files are used:

- `WPP<edition>_Demographic_Indicators_Medium.csv.gz`: one row per location
  and year, 1950 to 2100. `TPopulation1Jan` is the population on 1 January,
  in thousands with three decimals, so exact to the person.
- `WPP<edition>_CSV_files_update.zip`, when there is one: an interim update
  that replaces some countries' rows (in January 2026, Togo's).

Years up to `edition - 1` are estimates; later years are the medium
projection. 1 January of the edition year falls between the last estimate
(1 July of the year before) and the first projection, so it is flagged as a
projection too.
"""

import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import pandas as pd

SITE = "https://population.un.org/wpp/"
DOWNLOADS_LIST_URL = SITE + "assets/downloads.json"
INDICATORS_FILE = re.compile(r"/WPP(\d{4})_Demographic_Indicators_Medium\.csv\.gz$")
UPDATE_FILE = re.compile(r"/WPP(\d{4})_CSV_files_update\.zip$")
UPDATE_MEMBER = re.compile(r"Demographic_Indicators_Medium_Update\.csv$")
COLUMNS = ["LocID", "ISO3_code", "LocTypeName", "Location", "Time", "TPopulation1Jan"]
COUNTRY = "Country/Area"
WORLD = "World"
LICENCE = "CC BY 3.0 IGO (https://creativecommons.org/licenses/by/3.0/igo/), source: UN DESA"


class WppFormatError(ValueError):
    """The UN's file list or files do not look as this module expects."""


@dataclass(frozen=True)
class WppFiles:
    """The URLs of the files to download, and the edition they belong to."""

    edition: int
    indicators_url: str
    update_url: str | None


def file_urls(downloads_json: str) -> WppFiles:
    """Find the indicators file and the interim update, if any, in `downloads.json`.

    The list is nested (folders, groups, items, files); every `Path` in it is
    searched, so a reshuffle of the page's sections does not break this.
    """
    try:
        listing = json.loads(downloads_json)
    except ValueError as error:
        raise WppFormatError(f"{DOWNLOADS_LIST_URL} is not JSON: {error}") from error
    paths = sorted(set(all_paths(listing)))
    indicators = [p for p in paths if INDICATORS_FILE.search("/" + p)]
    if len(indicators) != 1:
        raise WppFormatError(
            f"Expected one Demographic_Indicators_Medium file in {DOWNLOADS_LIST_URL}, "
            f"found {indicators}"
        )
    edition = int(INDICATORS_FILE.search("/" + indicators[0]).group(1))  # type: ignore[union-attr]
    updates = [
        p for p in paths if (m := UPDATE_FILE.search("/" + p)) and int(m.group(1)) == edition
    ]
    if len(updates) > 1:
        raise WppFormatError(f"More than one interim update for WPP {edition}: {updates}")
    return WppFiles(
        edition=edition,
        indicators_url=SITE + quote(indicators[0]),
        update_url=SITE + quote(updates[0]) if updates else None,
    )


def all_paths(node: object) -> list[str]:
    """Every value of a `Path` key anywhere in a nested JSON structure."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "Path" and isinstance(value, str):
                found.append(value)
            else:
                found += all_paths(value)
    elif isinstance(node, list):
        for value in node:
            found += all_paths(value)
    return found


def read_indicators(source: Path | io.BytesIO) -> pd.DataFrame:
    """The columns this module needs from a (gzipped) indicators CSV."""
    try:
        table = pd.read_csv(
            source,
            usecols=COLUMNS,
            encoding="utf-8-sig",
            compression="gzip" if isinstance(source, Path) and source.suffix == ".gz" else None,
            dtype={"ISO3_code": "string", "Location": "string", "LocTypeName": "string"},
            low_memory=False,
        )
    except ValueError as error:  # a missing column is reported as a ValueError
        raise WppFormatError(f"Unexpected WPP indicators file: {error}") from error
    return table


def read_update(zip_path: Path) -> pd.DataFrame:
    """The indicators rows of the interim update zip."""
    with zipfile.ZipFile(zip_path) as archive:
        members = [name for name in archive.namelist() if UPDATE_MEMBER.search(name)]
        if len(members) != 1:
            raise WppFormatError(f"Expected one indicators file in {zip_path.name}: {members}")
        return read_indicators(io.BytesIO(archive.read(members[0])))


def apply_update(main: pd.DataFrame, update: pd.DataFrame) -> pd.DataFrame:
    """Replace every location of `update` in `main` by its updated rows."""
    replaced = set(update["LocID"])
    return pd.concat([main[~main["LocID"].isin(replaced)], update], ignore_index=True)


def countries(table: pd.DataFrame, edition: int, last_year: int) -> pd.DataFrame:
    """Countries and areas, 1 January of every year up to `last_year`, in persons.

    Columns: `iso3`, `name`, `year`, `population`, `projection` (bool).
    """
    rows = table[(table["LocTypeName"] == COUNTRY) & (table["Time"] <= last_year)]
    if rows["ISO3_code"].isna().any():
        raise WppFormatError("A WPP country has no ISO3 code")
    result = pd.DataFrame(
        {
            "iso3": rows["ISO3_code"].astype(str).to_numpy(),
            "name": rows["Location"].astype(str).to_numpy(),
            "year": rows["Time"].astype("int64").to_numpy(),
            # Thousands with three decimals: round, never truncate, to get persons.
            "population": (rows["TPopulation1Jan"] * 1000).round().astype("int64").to_numpy(),
            "projection": (rows["Time"] >= edition).to_numpy(),
        }
    )
    duplicated = result.duplicated(["iso3", "year"])
    if duplicated.any():
        raise WppFormatError(f"Repeated country-years: {result[duplicated].head().to_dict()}")
    return result.sort_values(["iso3", "year"], ignore_index=True)


def world_total(main: pd.DataFrame, updated: pd.DataFrame, last_year: int) -> pd.DataFrame:
    """WPP's World total on 1 January, in persons, corrected for the interim update.

    Columns `year`, `population`; for validation. The update replaces some
    countries' rows but not the World row (in January 2026 Togo fell by about
    a million), so the change in those countries is added to WPP's total.
    """

    def persons(rows: pd.DataFrame) -> pd.Series:
        selected = rows[rows["Time"] <= last_year]
        return (selected["TPopulation1Jan"] * 1000).round().groupby(selected["Time"]).sum()

    world = persons(main[main["LocTypeName"] == WORLD])
    changed = set(updated.loc[updated["LocTypeName"] == COUNTRY, "LocID"])
    if changed:
        before = persons(main[main["LocID"].isin(changed)])
        after = persons(updated[updated["LocID"].isin(changed)])
        world = (
            world
            + after.reindex(world.index, fill_value=0)
            - before.reindex(world.index, fill_value=0)
        )
    return pd.DataFrame(
        {"year": world.index.astype("int64"), "population": world.astype("int64").to_numpy()}
    )

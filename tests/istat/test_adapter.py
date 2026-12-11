"""Tests for the ISTAT adapter, on a miniature `data/interim/` written like steps 1-3 write it.

Two reference municipalities in UTS 201 (Torino), region 01. Municipality
001099 was merged into 001002, a new code, on 1 January 2021; POSAS 2021
already includes that merger, as POSAS 2023 really does. The census table
is on the reconstruction's list, like ISTAT's (ADR 0014); the 1982-2001
reconstructions are on the lists of 1991 and 2001, which here hold the
same two municipalities (ADR 0016).
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from popmap import build_crosswalk as step3
from popmap import fetch_boundaries as step2
from popmap import fetch_population as step1
from popmap.corrections import CORRECTIONS_TABLE
from popmap.harmonise import harmonise, harmonise_adapter
from popmap.istat import census, intercensal
from popmap.istat.adapter import IstatAdapter
from popmap.istat.boundaries import read_boundaries
from popmap.raw_cache import DownloadRecord, store
from tests.istat.test_boundaries import layers, write_zip


@pytest.fixture
def interim(tmp_path: Path) -> Path:
    folder = tmp_path / "interim"
    source = tmp_path / "zip"
    source.mkdir()
    zip_path = write_zip(source, layers())
    download = store(zip_path.read_bytes(), "https://x/Limiti01012026_g.zip", tmp_path, "now")
    step2.write_outputs(read_boundaries(zip_path, 2026), download, folder)

    pd.DataFrame(
        {
            "code": ["001001", "001002"],
            "name": ["Agliè", "Airasca"],
            "uts": ["201", "201"],
            "region": ["01", "01"],
            "nuts2": ["ITC1", "ITC1"],
            "nuts3": ["ITC11", "ITC11"],
        }
    ).to_parquet(folder / step3.REFERENCE_MUNICIPALITIES)
    pd.DataFrame(
        {
            "source_code": ["001001", "001002", "001099"],
            "valid_from": [None, "2021-01-01", None],
            "valid_to": [None, None, "2021-01-01"],
            "ref_code": ["001001", "001002", "001002"],
            "weight": [1.0, 1.0, 1.0],
            "method": ["identity", "identity", "merge"],
        }
    ).to_parquet(folder / step3.CROSSWALK_TABLE)
    pd.DataFrame(
        {
            "municipality_code": ["001001", "001099"] * 2,
            "municipality_name": ["Agliè", "Old"] * 2,
            "year": [2018, 2018, 2019, 2019],
            "population": [2600, 400, 2610, 390],
        }
    ).to_parquet(folder / step1.RECONSTRUCTION_TABLE)
    pd.DataFrame(
        {
            "municipality_code": ["001001", "001099", "001001", "001002"],
            "municipality_name": ["Agliè", "Old", "Agliè", "Airasca"],
            "year": [2019, 2019, 2021, 2021],
            "population": [2610, 390, 2620, 380],
            "is_estimate": [False, False, True, True],
        }
    ).to_parquet(folder / step1.POSAS_TABLE)
    # The 2020 balance ends on POSAS 2021 (ADR 0036). It is on the list of
    # 31 December 2020, before the merger. Old loses 12 people to corrections:
    # 3% of 390, a break for its reference municipality.
    pd.DataFrame(
        {
            "municipality_code": ["001001", "001099"],
            "year": [2020, 2020],
            "start": [2615, 395],
            "end": [2620, 380],
            "correction": [3, -12],
            "is_provisional": [False, False],
        }
    ).to_parquet(folder / step1.BALANCE_TABLE)
    for name in (step1.DOWNLOADS_LIST, step3.DOWNLOADS_LIST):
        (folder / name).write_text("[]")
    census_table = pd.DataFrame(
        {
            "municipality_code": ["001001", "001099"] * len(census.CENSUS_DATES),
            "year": [year for year in census.CENSUS_DATES for _ in range(2)],
            "population": [2000, 500] * len(census.CENSUS_DATES),
        }
    )
    census_record = DownloadRecord(
        url=census.census_url(), retrieved_at="now", size_bytes=1, sha256="0" * 64
    )
    census.write_census(census_table, census_record, census_dir(folder))
    write_intercensal(intercensal_dir(folder))
    return folder


def write_intercensal(folder: Path) -> None:
    """Both reconstructions for 001001 and 001099, 2000 and 500 people every year."""
    sources = []
    for period in intercensal.PERIODS:
        table = pd.DataFrame(
            {
                "municipality_code": ["001001", "001099"] * len(period.years),
                "year": [year for year in period.years for _ in range(2)],
                "population": [2000, 500] * len(period.years),
            }
        )
        intercensal.write_period(table, period, folder)
        record = {"url": f"https://x/{period.name}", "retrieved_at": "now", "size_bytes": 1}
        sources.append({"period": period.name, "download": record | {"sha256": "0" * 64}})
    (folder / intercensal.SOURCE_FILE).write_text(json.dumps({"periods": sources}))


def census_dir(interim: Path) -> Path:
    return interim.parent / "census"


def intercensal_dir(interim: Path) -> Path:
    return interim.parent / "intercensal"


def make_adapter(interim: Path) -> IstatAdapter:
    return IstatAdapter(interim, census_dir(interim), intercensal_dir(interim))


CENSUSES_ON_MAP = {year: date for year, date in census.CENSUS_DATES.items() if year < 1982}


def test_population_uses_reconstruction_before_posas_and_finds_each_list(interim):
    observed = make_adapter(interim).population()
    by_date = observed.groupby("ref_date").agg(
        series=("series", "first"), list_date=("list_date", "first")
    )
    assert by_date.to_dict(orient="index") == {
        **{
            date: {"series": "census", "list_date": "2019-12-31"}
            for date in CENSUSES_ON_MAP.values()
        },
        **{
            f"{year}-01-01": {"series": "reconstruction", "list_date": "1991-10-20"}
            for year in range(1982, 1992)
        },
        **{
            f"{year}-01-01": {"series": "reconstruction", "list_date": "2001-10-14"}
            for year in range(1992, 2002)
        },
        "2018-01-01": {"series": "reconstruction", "list_date": "2019-12-31"},
        "2019-01-01": {"series": "posas", "list_date": "2018-12-31"},
        "2021-01-01": {"series": "posas", "list_date": "2021-01-01"},  # merger included
    }


def test_units_have_hierarchy_names_and_nuts_where_territories_match(interim):
    units = make_adapter(interim).units().set_index(["level", "code"])
    assert units.loc[("municipality", "001001"), "parent_code"] == "201"
    assert units.loc[("province", "201"), "nuts3"] == "ITC11"
    assert units.loc[("region", "01"), "name"] == "Piemonte"
    assert units.loc[("country", "IT"), "parent_code"] is None


def test_harmonised_table_conserves_people_at_every_level(interim):
    table = harmonise_adapter(make_adapter(interim))
    totals = table.groupby(["year", "level"])["population"].sum().unstack()
    assert (totals.nunique(axis=1) == 1).all()
    assert list(totals["country"]) == [2500] * (len(CENSUSES_ON_MAP) + 20) + [3000, 3000, 3000]
    census_1951 = table[(table["level"] == "country") & (table["year"] == 1951)]
    assert census_1951["ref_date"].item() == "1951-11-04"
    merged = table[(table["code"] == "001002") & (table["year"] == 2019)]
    assert merged["population"].item() == 390


def test_corrections_are_dated_on_the_next_january_on_the_list_at_year_end(interim):
    corrections = make_adapter(interim).corrections()
    assert corrections[["source_code", "ref_date", "list_date", "population"]].to_dict(
        orient="records"
    ) == [
        {
            "source_code": "001001",
            "ref_date": "2021-01-01",
            "list_date": "2020-12-31",
            "population": 3,
        },
        {
            "source_code": "001099",
            "ref_date": "2021-01-01",
            "list_date": "2020-12-31",
            "population": -12,
        },
    ]


def test_harmonise_writes_corrections_and_flags_large_ones_as_breaks(interim):
    table = harmonise(make_adapter(interim), interim)
    corrections = pd.read_parquet(interim / CORRECTIONS_TABLE)
    by_unit = corrections.set_index(["level", "code"])["population"]
    assert by_unit.loc[("municipality", "001002")] == -12
    assert by_unit.loc[("province", "201")] == -9
    flagged = table[table["flags"].str.contains("break")]
    # -12 is 3% of 001002's 390 in 2019; -9 is 0.3% of the province's 3,000.
    assert list(zip(flagged["code"], flagged["year"], strict=True)) == [("001002", 2021)]
    assert flagged["flags"].item() == "break;estimate"


def test_reconstruction_overlap_compares_2019_on_reference_units(interim):
    overlap = make_adapter(interim).reconstruction_overlap()
    assert overlap.to_dict(orient="records") == [
        {"ref_code": "001001", "year": 2019, "reconstruction": 2610, "posas": 2610},
        {"ref_code": "001002", "year": 2019, "reconstruction": 390, "posas": 390},
    ]


def test_metadata_lists_sources_and_downloads(interim):
    metadata = make_adapter(interim).metadata()
    assert metadata.reference_version == "2026-01-01"
    assert metadata.nuts_version == "2024"
    urls = [d.url for d in metadata.downloads]
    assert urls == [
        "https://x/Limiti01012026_g.zip",
        census.census_url(),
        "https://x/1982-1991",
        "https://x/1992-2001",
    ]
    assert [b["before"] for b in metadata.breaks] == [1981, 1991, 2018]
    assert json.dumps(metadata.sources)  # serialisable for the manifest


def test_a_reconstruction_on_another_list_is_refused(interim):
    folder = intercensal_dir(interim)
    period = intercensal.PERIOD_1992_2001
    table = intercensal.read_period(period, folder)
    table.loc[table["municipality_code"] == "001099", "municipality_code"] = "001002"
    intercensal.write_period(table, period, folder)
    with pytest.raises(intercensal.IntercensalFormatError, match="001002"):
        make_adapter(interim).population()


def test_census_observations_can_keep_every_census_for_validation(interim):
    adapter = make_adapter(interim)
    every = adapter.census_observations()
    assert set(every["ref_date"]) == set(census.CENSUS_DATES.values())
    early = adapter.census_observations(before=1982)
    assert set(early["ref_date"]) == set(CENSUSES_ON_MAP.values())

"""Tests for the ISTAT adapter, on a miniature `data/interim/` written like steps 1-3 write it.

Two reference municipalities in UTS 201 (Torino), region 01. Municipality
001099 was merged into 001002, a new code, on 1 January 2021; POSAS 2021
already includes that merger, as POSAS 2023 really does.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from popmap import build_crosswalk as step3
from popmap import fetch_boundaries as step2
from popmap import fetch_population as step1
from popmap.harmonise import harmonise_adapter
from popmap.istat.adapter import IstatAdapter
from popmap.istat.boundaries import read_boundaries
from popmap.raw_cache import store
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
    for name in (step1.DOWNLOADS_LIST, step3.DOWNLOADS_LIST):
        (folder / name).write_text("[]")
    return folder


def test_population_uses_reconstruction_before_posas_and_finds_each_list(interim):
    observed = IstatAdapter(interim).population()
    by_date = observed.groupby("ref_date").agg(
        series=("series", "first"), list_date=("list_date", "first")
    )
    assert by_date.to_dict(orient="index") == {
        "2018-01-01": {"series": "reconstruction", "list_date": "2019-12-31"},
        "2019-01-01": {"series": "posas", "list_date": "2018-12-31"},
        "2021-01-01": {"series": "posas", "list_date": "2021-01-01"},  # merger included
    }


def test_units_have_hierarchy_names_and_nuts_where_territories_match(interim):
    units = IstatAdapter(interim).units().set_index(["level", "code"])
    assert units.loc[("municipality", "001001"), "parent_code"] == "201"
    assert units.loc[("province", "201"), "nuts3"] == "ITC11"
    assert units.loc[("region", "01"), "name"] == "Piemonte"
    assert units.loc[("country", "IT"), "parent_code"] is None


def test_harmonised_table_conserves_people_at_every_level(interim):
    table = harmonise_adapter(IstatAdapter(interim))
    totals = table.groupby(["year", "level"])["population"].sum().unstack()
    assert (totals.nunique(axis=1) == 1).all()
    assert list(totals["country"]) == [3000, 3000, 3000]
    merged = table[(table["code"] == "001002") & (table["year"] == 2019)]
    assert merged["population"].item() == 390


def test_reconstruction_overlap_compares_2019_on_reference_units(interim):
    overlap = IstatAdapter(interim).reconstruction_overlap()
    assert overlap.to_dict(orient="records") == [
        {"ref_code": "001001", "year": 2019, "reconstruction": 2610, "posas": 2610},
        {"ref_code": "001002", "year": 2019, "reconstruction": 390, "posas": 390},
    ]


def test_metadata_lists_sources_and_downloads(interim):
    metadata = IstatAdapter(interim).metadata()
    assert metadata.reference_version == "2026-01-01"
    assert metadata.nuts_version == "2024"
    assert [d.url for d in metadata.downloads] == ["https://x/Limiti01012026_g.zip"]
    assert json.dumps(metadata.sources)  # serialisable for the manifest

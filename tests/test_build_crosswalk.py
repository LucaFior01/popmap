"""Tests for the build_crosswalk step, against a fake SITUAS serving the real event excerpt."""

import json
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
import pytest
from shapely.geometry import Point

from popmap.build_crosswalk import (
    CROSSWALK_REPORT,
    CROSSWALK_TABLE,
    DOWNLOADS_LIST,
    build_crosswalk,
)
from popmap.crosswalk import CrosswalkError
from popmap.fetch_boundaries import LAYER_FILES, REFERENCE
from popmap.http import ThrottledClient
from popmap.istat.situas import report_url
from tests.test_crosswalk import FIXTURES
from tests.test_crosswalk import REFERENCE as REFERENCE_CODES

EVENTS_JSON = (FIXTURES / "situas_129_excerpt.json").read_bytes()


def municipalities_json(codes: set[str]) -> bytes:
    rows = [
        {"PRO_COM_T": code, "COMUNE": f"Comune {code}", "COD_UTS": code[:3], "COD_REG": "01"}
        for code in codes
    ]
    return json.dumps({"resultset": rows}).encode()


def prepare_interim(interim: Path, boundary_codes: set[str]) -> None:
    interim.mkdir()
    (interim / REFERENCE).write_text(json.dumps({"year": 2026, "reference_date": "2026-01-01"}))
    codes = sorted(boundary_codes)
    gpd.GeoDataFrame(
        {"PRO_COM_T": codes}, geometry=[Point(0, 0)] * len(codes), crs="EPSG:32632"
    ).to_parquet(interim / LAYER_FILES["municipalities"])


def client_for(site: dict[str, bytes], requested: list[str]) -> ThrottledClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        return httpx.Response(200, content=site[url]) if url in site else httpx.Response(404)

    return ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


SITE = {
    report_url(129, "2026-01-01"): EVENTS_JSON,
    report_url(61, "2026-01-01"): municipalities_json(REFERENCE_CODES),
}


def test_builds_and_writes_the_crosswalk_and_report(tmp_path):
    interim = tmp_path / "interim"
    prepare_interim(interim, REFERENCE_CODES)
    requested: list[str] = []
    result = build_crosswalk(client_for(SITE, requested), tmp_path / "raw", interim)

    assert requested == list(SITE)
    table = pd.read_parquet(interim / CROSSWALK_TABLE)
    assert len(table) == len(result.crosswalk)
    report = json.loads((interim / CROSSWALK_REPORT).read_text(encoding="utf-8"))
    assert report["reference_date"] == "2026-01-01"
    later = {(e["date"], e["name"]) for e in report["events_after_reference_date"]}
    assert ("2026-02-21", "Castegnero") in later
    assert {e["name"] for e in report["cross_uts_partial_transfers"]} == {"Posada", "Budoni"}
    assert len(json.loads((interim / DOWNLOADS_LIST).read_text())) == 2


def test_situas_list_must_match_the_boundaries(tmp_path):
    interim = tmp_path / "interim"
    prepare_interim(interim, REFERENCE_CODES - {"112050"})
    with pytest.raises(CrosswalkError, match="only in SITUAS \\['112050'\\]"):
        build_crosswalk(client_for(SITE, []), tmp_path / "raw", interim)
    assert not (interim / CROSSWALK_TABLE).exists()


def test_missing_boundaries_step_is_explained(tmp_path):
    with pytest.raises(CrosswalkError, match="run `popmap fetch-boundaries` first"):
        build_crosswalk(client_for(SITE, []), tmp_path / "raw", tmp_path / "interim")

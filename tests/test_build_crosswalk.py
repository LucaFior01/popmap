"""Tests for the build_crosswalk step, against a fake SITUAS serving the real event excerpt."""

import io
import json
import zipfile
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
from popmap.istat.sardinia_codes import CODES_PAGE_URL, SardiniaCodesError
from popmap.istat.situas import report_url
from tests.test_crosswalk import FIXTURES
from tests.test_crosswalk import REFERENCE as REFERENCE_CODES

EVENTS_JSON = (FIXTURES / "situas_129_excerpt.json").read_bytes()


def municipalities_json(codes: set[str]) -> bytes:
    rows = [
        {
            "PRO_COM_T": code,
            "COMUNE": f"Comune {code}",
            "COD_UTS": code[:3],
            "COD_REG": "01",
            "COM_NUTS2_2024": "ITC1",
            "COM_NUTS3_2024": "ITC11",
        }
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


SARDINIA_URL = (
    "https://www.istat.it/wp-content/uploads/2024/09/"
    "Codici-statistici-e-denominazioni-delle-unita-amministrative-della-Sardegna.zip"
)
# The Sardinian recodes of 1 January 2026 in the event excerpt.
EXCERPT_PAIRS = [
    ("090001", "113001"),
    ("090064", "112050"),
    ("090091", "113009"),
    ("091073", "114043"),
]


def sardinia_zip(pairs: list[tuple[str, str]]) -> bytes:
    """A Sardinian code file laid out like the real one, holding `pairs`."""
    lines = [
        "Codici statistici [...] della Sardegna. In vigore dal 1° gennaio 2026;;;;;;",
        '"Denominazione Provincia/\nCittà metropolitana";"Codice Provincia/\nCittà metropolitana";'
        "Codice Comune;Denominazione Comune;Codice Comune precedente;"
        '"Codice Provincia/\nCittà metropolitana precedente";"Denominazione precedente"',
    ]
    lines += [f"X;{new[:3]};{new};Comune {new};{old};{old[:3]};Y" for old, new in pairs]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Sardegna/Elenco.csv", "\r\n".join(lines).encode("cp1252"))
    return buffer.getvalue()


def site(pairs: list[tuple[str, str]] = EXCERPT_PAIRS) -> dict[str, bytes]:
    return {
        report_url(129, "2026-01-01"): EVENTS_JSON,
        report_url(61, "2026-01-01"): municipalities_json(REFERENCE_CODES),
        CODES_PAGE_URL: f'<html><a href="{SARDINIA_URL}">Sardegna</a></html>'.encode(),
        SARDINIA_URL: sardinia_zip(pairs),
    }


SITE = site()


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
    assert report["sardinia_code_pairs_checked"] == 4
    assert len(json.loads((interim / DOWNLOADS_LIST).read_text())) == 3


def test_sardinian_code_file_must_agree_with_situas(tmp_path):
    interim = tmp_path / "interim"
    prepare_interim(interim, REFERENCE_CODES)
    wrong = [*EXCERPT_PAIRS[:3], ("091073", "114044")]
    with pytest.raises(SardiniaCodesError, match="disagree"):
        build_crosswalk(client_for(site(wrong), []), tmp_path / "raw", interim)
    assert not (interim / CROSSWALK_TABLE).exists()


def test_situas_list_must_match_the_boundaries(tmp_path):
    interim = tmp_path / "interim"
    prepare_interim(interim, REFERENCE_CODES - {"112050"})
    with pytest.raises(CrosswalkError, match="only in SITUAS \\['112050'\\]"):
        build_crosswalk(client_for(SITE, []), tmp_path / "raw", interim)
    assert not (interim / CROSSWALK_TABLE).exists()


def test_missing_boundaries_step_is_explained(tmp_path):
    with pytest.raises(CrosswalkError, match="run `popmap fetch-boundaries` first"):
        build_crosswalk(client_for(SITE, []), tmp_path / "raw", tmp_path / "interim")

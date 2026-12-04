"""Tests for the fetch_boundaries step, against a fake istat.it serving a miniature boundary zip."""

import json
from pathlib import Path

import geopandas as gpd
import httpx
import pytest

from popmap.fetch_boundaries import DOWNLOADS_LIST, LAYER_FILES, REFERENCE, fetch_boundaries
from popmap.http import ThrottledClient
from popmap.istat.boundaries import BOUNDARIES_PAGE_URL, BoundaryError
from tests.istat.test_boundaries import layers, write_zip

ZIP_URL = (
    "https://www.istat.it/storage/cartografia/confini_amministrativi/"
    "generalizzati/2026/Limiti01012026_g.zip"
)
PAGE = f"""<html><body>
<a href="{ZIP_URL.replace("2026", "2025")}">2025</a>
<a href="{ZIP_URL}">2026</a>
</body></html>"""


def client_for(zip_bytes: bytes, requested: list[str]) -> ThrottledClient:
    site = {BOUNDARIES_PAGE_URL: PAGE.encode(), ZIP_URL: zip_bytes}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        return httpx.Response(200, content=site[url]) if url in site else httpx.Response(404)

    return ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


def miniature_zip(tmp_path: Path, province_scale: float = 1.0) -> bytes:
    source = tmp_path / "source"
    source.mkdir()
    return write_zip(source, layers(province_scale=province_scale)).read_bytes()


def test_downloads_newest_file_and_writes_layers(tmp_path):
    zip_bytes = miniature_zip(tmp_path)
    requested: list[str] = []
    interim = tmp_path / "interim"
    client = client_for(zip_bytes, requested)
    result = fetch_boundaries(client, tmp_path / "raw", interim, now=lambda: "2026-12-04T00:00:00Z")

    assert requested == [BOUNDARIES_PAGE_URL, ZIP_URL]
    assert result.boundaries.reference_date == "2026-01-01"
    assert result.download.path.parent == tmp_path / "raw"

    municipalities = gpd.read_parquet(interim / LAYER_FILES["municipalities"])
    assert list(municipalities["PRO_COM_T"]) == ["001001", "001002"]
    assert municipalities.crs.to_epsg() == 32632
    assert json.loads((interim / REFERENCE).read_text()) == {
        "year": 2026,
        "reference_date": "2026-01-01",
        "units": {"regions": 1, "provinces": 1, "municipalities": 2},
    }
    [record] = json.loads((interim / DOWNLOADS_LIST).read_text())
    assert record["url"] == ZIP_URL
    assert record["sha256"] == result.download.record.sha256


def test_failed_check_writes_nothing(tmp_path):
    zip_bytes = miniature_zip(tmp_path, province_scale=1.01)
    interim = tmp_path / "interim"
    with pytest.raises(BoundaryError):
        fetch_boundaries(client_for(zip_bytes, []), tmp_path / "raw", interim)
    assert not interim.exists()

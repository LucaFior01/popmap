"""Tests for the fetch_population step, against a fake demo.istat.it built from real excerpts."""

import io
import json
import zipfile
from pathlib import Path

import httpx
import pandas as pd
import pytest

from popmap.fetch_population import (
    CROSS_CHECK_REPORT,
    DOWNLOADS_LIST,
    POSAS_TABLE,
    RECONSTRUCTION_TABLE,
    fetch_population,
)
from popmap.http import SourceUnavailableError, ThrottledClient

FIXTURES = Path(__file__).parent / "istat" / "fixtures"
SITE = "https://demo.istat.it"


def zipped(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def posas_zip(year: int, estimate: bool) -> bytes:
    text = (FIXTURES / "POSAS_2026_excerpt.csv").read_text(encoding="utf-8-sig")
    text = text.replace(
        "gennaio 2026 (stima)", f"gennaio {year}" + (" (stima)" if estimate else "")
    )
    return zipped({f"POSAS_{year}_it_Comuni.csv": ("﻿" + text).encode("utf-8")})


def year_page(year: int) -> str:
    """A POS page with the drop-down offering 2025 and 2026, showing `year`."""
    return f"""<html><body><form>
    <select class="w3-select" name="a" id="a0">
    <option value="2026">2026</option><option value="2025">2025</option>
    </select></form>
    <a href="../data/posas/POSAS_{year}_it_Province.zip">Province</a>
    <a href="../data/posas/POSAS_{year}_it_Comuni.zip">Comuni</a>
    </body></html>"""


def fake_site(broken: set[str] | None = None) -> dict[str, bytes]:
    """URL -> body for every address the step should request."""
    reconstruction = zipped(
        {
            "PopolazioneEta-SingolaArea-Comune_001001-Agliè.csv": (
                FIXTURES / "PopolazioneEta-SingolaArea-Comune_001001-Aglie.csv"
            ).read_bytes(),
            "PopolazioneEta-SingolaArea-Comune_001316-Mappano.csv": (
                FIXTURES / "PopolazioneEta-SingolaArea-Comune_001316-Mappano.csv"
            ).read_bytes(),
        }
    )
    return {
        f"{SITE}/app/?i=POS": year_page(2026).encode(),
        f"{SITE}/app/?i=POS&a=2025": year_page(2025).encode(),
        f"{SITE}/app/?i=POS&a=2026": year_page(2026).encode(),
        f"{SITE}/data/posas/POSAS_2025_it_Comuni.zip": posas_zip(2025, estimate=False),
        f"{SITE}/data/posas/POSAS_2026_it_Comuni.zip": posas_zip(2026, estimate=True),
        f"{SITE}/app/?i=RIC": (FIXTURES / "ric.html").read_bytes(),
        f"{SITE}/data/ricostruzione/PopolazioneEta-SingolaArea-Comuni.zip": reconstruction,
    }


def client_for(site: dict[str, bytes], requested: list[str]) -> ThrottledClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested.append(url)
        return httpx.Response(200, content=site[url]) if url in site else httpx.Response(404)

    return ThrottledClient(transport=httpx.MockTransport(handler), sleep=lambda _: None)


def test_downloads_every_file_and_writes_tidy_tables(tmp_path):
    requested: list[str] = []
    site = fake_site()
    result = fetch_population(client_for(site, requested), tmp_path / "raw", tmp_path / "out")

    # Every page and file, then one SDMX query, which this fake site does not serve.
    sdmx = [url for url in requested if "esploradati" in url]
    assert sorted(url for url in requested if url not in sdmx) == sorted(site)
    assert len(sdmx) == 1
    assert sorted(result.downloads.posas) == [2025, 2026]

    posas = pd.read_parquet(tmp_path / "out" / POSAS_TABLE)
    assert list(posas.columns) == [
        "municipality_code",
        "municipality_name",
        "year",
        "population",
        "is_estimate",
    ]
    estimate_by_year = posas.groupby("year")["is_estimate"].first().to_dict()
    assert estimate_by_year == {2025: False, 2026: True}
    assert len(posas) == 4  # 2 municipalities x 2 years

    reconstruction = pd.read_parquet(tmp_path / "out" / RECONSTRUCTION_TABLE)
    assert len(reconstruction) == 2 * 18


def test_download_list_has_url_and_checksum_of_every_file(tmp_path):
    site = fake_site()
    fetch_population(client_for(site, []), tmp_path / "raw", tmp_path / "out")
    listed = json.loads((tmp_path / "out" / DOWNLOADS_LIST).read_text())
    zip_urls = sorted(url for url in site if url.endswith(".zip"))
    assert [entry["url"] for entry in listed] == zip_urls
    for entry in listed:
        assert entry["size_bytes"] == len(site[entry["url"]])
        assert len(entry["sha256"]) == 64
        assert (tmp_path / "raw" / f"{entry['sha256']}-{entry['url'].rsplit('/', 1)[1]}").exists()


def test_failed_download_writes_nothing(tmp_path):
    site = fake_site()
    del site[f"{SITE}/data/ricostruzione/PopolazioneEta-SingolaArea-Comuni.zip"]
    with pytest.raises(SourceUnavailableError):
        fetch_population(client_for(site, []), tmp_path / "raw", tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_unanswered_sdmx_cross_check_is_skipped_and_reported(tmp_path):
    result = fetch_population(client_for(fake_site(), []), tmp_path / "raw", tmp_path / "out")
    assert result.cross_check.status == "skipped"
    report = json.loads((tmp_path / "out" / CROSS_CHECK_REPORT).read_text())
    assert report["status"] == "skipped"
    assert "HTTP 404" in report["skipped_reason"]

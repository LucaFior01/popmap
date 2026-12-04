"""Tests for the boundary reader, on small synthetic shapefiles laid out like ISTAT's zip.

The real 2026 zip is 10 MB, too big for the repository, so the tests build a
miniature with the same folder and file names, the same attribute columns,
UTM 32N coordinates and no .cpg file (as in the real zip, ADR 0004).
"""

import zipfile
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.affinity import scale
from shapely.geometry import box

from popmap.istat.boundaries import BoundaryError, newest_generalised_url, read_boundaries

FIXTURES = Path(__file__).parent / "fixtures"
UTM32N = "EPSG:32632"


def municipalities() -> gpd.GeoDataFrame:
    # Two 10 km x 10 km municipalities side by side, in UTS 1 (Torino) of region 1 (Piemonte).
    return gpd.GeoDataFrame(
        {
            "PRO_COM_T": ["001001", "001002"],
            "COMUNE": ["Agliè", "Airasca"],
            "COMUNE_A": [None, None],
            "COD_UTS": [201, 201],  # numbers, as in the real file
            "COD_REG": [1, 1],
        },
        geometry=[
            box(400_000, 5_000_000, 410_000, 5_010_000),
            box(410_000, 5_000_000, 420_000, 5_010_000),
        ],
        crs=UTM32N,
    )


def layers(province_scale: float = 1.0, crs: str = UTM32N) -> dict[str, gpd.GeoDataFrame]:
    whole = box(400_000, 5_000_000, 420_000, 5_010_000)
    return {
        "Com": municipalities().to_crs(crs),
        "ProvCM": gpd.GeoDataFrame(
            {
                "COD_UTS": [201],
                "DEN_UTS": ["Torino"],
                "COD_REG": [1],
                "SIGLA": ["TO"],
                "TIPO_UTS": ["Città metropolitana"],
            },
            geometry=[scale(whole, province_scale, 1.0)],
            crs=UTM32N,
        ).to_crs(crs),
        "Reg": gpd.GeoDataFrame(
            {"COD_REG": [1], "DEN_REG": ["Piemonte"]}, geometry=[whole], crs=UTM32N
        ).to_crs(crs),
    }


def write_zip(tmp_path: Path, frames: dict[str, gpd.GeoDataFrame], year: int = 2026) -> Path:
    """Write each layer as <Prefix>0101<year>_g/<Prefix>0101<year>_g_WGS84.* inside one zip."""
    zip_path = tmp_path / f"Limiti0101{year}_g.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for prefix, frame in frames.items():
            stem = f"{prefix}0101{year}_g"
            folder = tmp_path / stem
            folder.mkdir()
            frame.to_file(folder / f"{stem}_WGS84.shp", encoding="utf-8")
            for part in folder.iterdir():
                if part.suffix != ".cpg":  # the real zip has no .cpg
                    archive.write(part, f"{stem}/{part.name}")
    return zip_path


def test_newest_generalised_file_is_found_on_the_real_page():
    html = (FIXTURES / "boundaries_page.html").read_text(encoding="utf-8")
    assert newest_generalised_url(html) == (
        2026,
        "https://www.istat.it/storage/cartografia/confini_amministrativi/"
        "generalizzati/2026/Limiti01012026_g.zip",
    )


def test_page_without_boundary_links_fails_loudly():
    with pytest.raises(BoundaryError, match="probably moved or changed"):
        newest_generalised_url("<html><body>Page not found</body></html>")


def test_reads_layers_with_padded_codes_and_utf8_names(tmp_path):
    result = read_boundaries(write_zip(tmp_path, layers()), 2026)
    assert result.reference_date == "2026-01-01"
    assert list(result.municipalities["PRO_COM_T"]) == ["001001", "001002"]
    assert list(result.municipalities["COD_UTS"]) == ["201", "201"]
    assert list(result.provinces["COD_REG"]) == ["01"]
    assert result.municipalities["COMUNE"].iloc[0] == "Agliè"  # not "AgliÃ¨"
    assert result.regions.crs.to_epsg() == 32632


def test_other_projection_is_refused(tmp_path):
    with pytest.raises(BoundaryError, match="EPSG:32632"):
        read_boundaries(write_zip(tmp_path, layers(crs="EPSG:4326")), 2026)


def test_area_difference_over_tolerance_is_refused(tmp_path):
    # Province layer 0.3% wider than its municipalities (tolerance 0.2%, ADR 0009).
    with pytest.raises(BoundaryError, match="more than 0.2%"):
        read_boundaries(write_zip(tmp_path, layers(province_scale=1.003)), 2026)


def test_area_difference_within_tolerance_is_accepted(tmp_path):
    read_boundaries(write_zip(tmp_path, layers(province_scale=1.0015)), 2026)


def test_codes_must_match_between_layers(tmp_path):
    frames = layers()
    frames["Com"]["COD_UTS"] = [201, 202]
    with pytest.raises(BoundaryError, match="only in municipalities"):
        read_boundaries(write_zip(tmp_path, frames), 2026)


def test_missing_layer_is_refused(tmp_path):
    frames = layers()
    del frames["Reg"]
    with pytest.raises(BoundaryError, match="Reg01012026"):
        read_boundaries(write_zip(tmp_path, frames), 2026)

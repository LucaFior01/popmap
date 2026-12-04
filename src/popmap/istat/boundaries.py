"""Find, read and check ISTAT's administrative boundary files (ADR 0004).

ISTAT publishes "Confini delle unità amministrative a fini statistici" as one
zip per 1 January, linked from a single page on istat.it. The generalised
version (`Limiti0101<YYYY>_g.zip`) holds four shapefiles: municipalities
(`Com...`), supra-municipal units (`ProvCM...`), regions (`Reg...`) and
macro-areas (`RipGeo...`, not used).

Facts from ADR 0004 that this module relies on and checks:

- The coordinates are UTM zone 32N (EPSG:32632), even though the file names
  end in `_WGS84` (the datum). The reader asserts the projection rather than
  trusting the name.
- Text in the attribute tables is UTF-8, but nothing in the zip says so, so
  a reader left to guess would garble "Agliè". The encoding is always given.
- The newest file fixes the reference geography (ADR 0001): its date is the
  `version` in every unit identifier.
"""

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin

import geopandas as gpd
import pandas as pd
import pyproj

from popmap.istat.demo_site import links_on_page

BOUNDARIES_PAGE_URL = (
    "https://www.istat.it/notizia/"
    "confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/"
)
GENERALISED_FILE = re.compile(r"Limiti0101(\d{4})_g\.zip$")
EXPECTED_CRS = pyproj.CRS.from_epsg(32632)
AREA_TOLERANCE = 0.002  # 0.2%: ADR 0004 as amended by ADR 0009


class BoundaryError(ValueError):
    """The boundary page or file does not look as this module expects."""


def newest_generalised_url(page_html: str) -> tuple[int, str]:
    """Return the year and absolute URL of the newest `Limiti0101YYYY_g.zip` on the page.

    Years without a 1 January file (2011, ADR 0004) are simply absent; the
    code never assumes one file per year.
    """
    found: dict[int, str] = {}
    for link in links_on_page(page_html):
        match = GENERALISED_FILE.search(link)
        if match:
            found[int(match.group(1))] = urljoin(BOUNDARIES_PAGE_URL, link)
    if not found:
        raise BoundaryError(
            f"No link to a Limiti0101YYYY_g.zip file on {BOUNDARIES_PAGE_URL}. "
            "The page has probably moved or changed."
        )
    year = max(found)
    return year, found[year]


@dataclass(frozen=True)
class Boundaries:
    """The three layers used, all in EPSG:32632, as of 1 January `year`.

    Columns kept (others dropped):
    - `regions`: `COD_REG` (str, 2 digits), `DEN_REG`, `geometry`
    - `provinces`: `COD_UTS` (str, 3 digits), `DEN_UTS`, `COD_REG`, `SIGLA`,
      `TIPO_UTS`, `geometry`
    - `municipalities`: `PRO_COM_T` (str, 6 digits), `COMUNE`, `COMUNE_A`,
      `COD_UTS`, `COD_REG`, `geometry`
    """

    year: int
    regions: gpd.GeoDataFrame
    provinces: gpd.GeoDataFrame
    municipalities: gpd.GeoDataFrame

    @property
    def reference_date(self) -> str:
        """The reference version of the geography (ADR 0001), for example "2026-01-01"."""
        return f"{self.year}-01-01"


LAYERS = {
    "regions": ("Reg", ["COD_REG", "DEN_REG"]),
    "provinces": ("ProvCM", ["COD_UTS", "DEN_UTS", "COD_REG", "SIGLA", "TIPO_UTS"]),
    "municipalities": ("Com", ["PRO_COM_T", "COMUNE", "COMUNE_A", "COD_UTS", "COD_REG"]),
}
# Codes are stored as numbers in the shapefiles; they are padded to ISTAT's fixed widths.
CODE_WIDTHS = {"COD_REG": 2, "COD_UTS": 3, "PRO_COM_T": 6}


def read_boundaries(zip_path: Path, year: int) -> Boundaries:
    """Read the region, UTS and municipality layers from a `Limiti0101YYYY_g.zip`."""
    with zipfile.ZipFile(zip_path) as archive:
        shapefiles = [name for name in archive.namelist() if name.lower().endswith(".shp")]
    layers: dict[str, gpd.GeoDataFrame] = {}
    for layer, (prefix, columns) in LAYERS.items():
        name = _find_layer(shapefiles, prefix, year)
        frame = gpd.read_file(f"zip://{zip_path.resolve()}!{name}", encoding="utf-8")
        if frame.crs is None or not pyproj.CRS(frame.crs).equals(
            EXPECTED_CRS, ignore_axis_order=True
        ):
            raise BoundaryError(
                f"{name}: projection is {frame.crs}, expected UTM 32N (EPSG:32632)."
            )
        missing = [column for column in columns if column not in frame.columns]
        if missing:
            raise BoundaryError(f"{name}: missing attribute columns {missing}")
        frame = frame[[*columns, "geometry"]].copy()
        for column in columns:
            if column in CODE_WIDTHS:
                frame[column] = _code_column(frame[column], CODE_WIDTHS[column])
        frame = frame.set_crs(EXPECTED_CRS, allow_override=True)
        layers[layer] = frame
    boundaries = Boundaries(year=year, **layers)
    check_boundaries(boundaries)
    return boundaries


def _find_layer(shapefiles: list[str], prefix: str, year: int) -> str:
    """Return the one shapefile in the zip whose name starts with `<prefix>0101<year>`."""
    stem = f"{prefix}0101{year}"
    matches = [name for name in shapefiles if PurePosixPath(name).name.startswith(stem)]
    if len(matches) != 1:
        raise BoundaryError(f"Expected one {stem}* shapefile in the zip, found {matches}")
    return matches[0]


def _code_column(values: pd.Series, width: int) -> pd.Series:
    """Turn a code column (number or text) into zero-padded strings of `width` digits."""
    text = values.astype("int64").astype(str) if values.dtype.kind in "iuf" else values.astype(str)
    padded = text.str.zfill(width)
    if not padded.str.fullmatch(rf"\d{{{width}}}").all():
        raise BoundaryError(f"Codes that are not {width} digits: {list(padded[:5])}")
    return padded


def check_boundaries(boundaries: Boundaries) -> None:
    """Check that the three layers fit together, raising `BoundaryError` if not.

    ADR 0004: dissolving the municipalities by `COD_UTS` must give the same
    set of codes as the province layer, with areas equal within
    `AREA_TOLERANCE` (0.2%, ADR 0009). The
    same is checked for regions. Codes must be unique within each layer.
    """
    for name, frame, key in [
        ("regions", boundaries.regions, "COD_REG"),
        ("provinces", boundaries.provinces, "COD_UTS"),
        ("municipalities", boundaries.municipalities, "PRO_COM_T"),
    ]:
        duplicated = frame.loc[frame[key].duplicated(), key]
        if len(duplicated):
            raise BoundaryError(f"{name}: {key} values used twice: {list(duplicated)[:5]}")

    for upper, key in [(boundaries.provinces, "COD_UTS"), (boundaries.regions, "COD_REG")]:
        from_municipalities = boundaries.municipalities.geometry.area.groupby(
            boundaries.municipalities[key]
        ).sum()
        official = upper.set_index(key).geometry.area
        if set(from_municipalities.index) != set(official.index):
            only_m = sorted(set(from_municipalities.index) - set(official.index))
            only_u = sorted(set(official.index) - set(from_municipalities.index))
            raise BoundaryError(
                f"{key}: codes only in municipalities {only_m[:5]}, only in layer {only_u[:5]}"
            )
        relative = (from_municipalities / official.reindex(from_municipalities.index) - 1).abs()
        off = relative[relative > AREA_TOLERANCE]
        if len(off):
            raise BoundaryError(
                f"{key}: municipal areas differ from the official layer by more than "
                f"{AREA_TOLERANCE:.1%} "
                f"for {dict(off.round(4).head(5))}"
            )

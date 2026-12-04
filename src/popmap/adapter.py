"""The interface every data source implements (SPEC section 4.3, ADR 0001).

Adding a source or a country means writing one class that satisfies
`GeographyAdapter`, with its tests; the harmonisation core (`harmonise.py`),
the metrics and the front end do not change. The PoC has one adapter,
`istat.adapter.IstatAdapter`.

Tables are pandas DataFrames (ADR 0006) with the columns listed below.
Codes are strings; populations are int64; dates are ISO strings.
"""

from dataclasses import dataclass, field
from typing import Protocol

import geopandas as gpd
import pandas as pd

from popmap.raw_cache import DownloadRecord

LEVELS = ["municipality", "province", "region", "country"]  # finest first

# Columns of `units()`: one row per unit of the reference geography, every level.
UNIT_COLUMNS = ["level", "code", "name", "parent_code", "nuts2", "nuts3"]

# Columns of `population()`: one row per source unit and reference date.
# `list_date` is the date of the unit list the figure is coded on: the
# crosswalk row in force at the end of that day maps it (crosswalk.py).
OBSERVATION_COLUMNS = [
    "source_code",
    "ref_date",
    "list_date",
    "population",
    "is_estimate",
    "series",
]

# Columns of `crosswalk()`, as fixed by ADR 0005.
CROSSWALK_COLUMNS = ["source_code", "valid_from", "valid_to", "ref_code", "weight", "method"]


@dataclass(frozen=True)
class SourceMetadata:
    """What the about panel and the manifest say about a source."""

    scheme: str
    reference_version: str
    population_concept: str
    date_convention: str
    nuts_version: str
    sources: list[dict[str, str | None]]  # name, url, licence (None until verified)
    downloads: list[DownloadRecord] = field(default_factory=list)


class GeographyAdapter(Protocol):
    """A source of units, population, boundaries and a crosswalk for one geography scheme."""

    scheme: str  # "istat"; later "nuts"

    def reference_version(self) -> str:
        """The date of the reference geography, for example "2026-01-01"."""
        ...

    def units(self) -> pd.DataFrame:
        """Units and hierarchy at the reference version (`UNIT_COLUMNS`).

        `parent_code` is the code of the parent at the next coarser level;
        empty for the country. `nuts2`/`nuts3` are in `metadata().nuts_version`,
        empty where a unit does not nest in one NUTS region.
        """
        ...

    def population(self) -> pd.DataFrame:
        """Population by source unit and reference date (`OBSERVATION_COLUMNS`)."""
        ...

    def boundaries(self) -> dict[str, gpd.GeoDataFrame]:
        """Shapes of the reference geography by level, columns `code` and `geometry`,
        in a projected CRS so that areas and centroids are meaningful."""
        ...

    def crosswalk(self) -> pd.DataFrame:
        """Source unit lifetimes onto reference municipalities (`CROSSWALK_COLUMNS`)."""
        ...

    def metadata(self) -> SourceMetadata:
        """Source URLs, licences, release files, population concept and date convention."""
        ...

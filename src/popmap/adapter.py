"""The interface every data source implements (SPEC section 4.3, ADR 0001).

Adding a source or a country means writing one class that satisfies
`GeographyAdapter`, with its tests; the harmonisation core (`harmonise.py`),
the metrics and the front end do not change. There is one adapter per scope
(ADR 0020): `istat.adapter.IstatAdapter` (Italy), `world.adapter.WorldAdapter`
(countries, UN) and `europe.adapter.EuropeAdapter` (NUTS regions, Eurostat).

Tables are pandas DataFrames (ADR 0006) with the columns listed below.
Codes are strings; populations are int64; dates are ISO strings.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import geopandas as gpd
import pandas as pd

from popmap.raw_cache import DownloadRecord

# Columns of `units()`: one row per unit of the reference geography, every level.
# `name_en` and `name_it` are optional: empty where the unit has no name of its
# own in that language and `name` is used instead.
UNIT_COLUMNS = ["level", "code", "name", "name_en", "name_it", "parent_code", "nuts2", "nuts3"]

# What a population figure counts (ADR 0024): people usually living there
# (resident), the legal population of Italian censuses, or people present on
# the census night.
CONCEPTS = ("resident", "legal", "present")
# Flags an observation can carry (ADR 0024). In tables they are one string,
# sorted and joined with ";", so that pandas can group and compare them;
# "" means no flag.
FLAGS = ("estimate", "projection", "interpolated", "modelled", "break")

# Columns of `population()`: one row per source unit and reference date.
# `list_date` is the date of the unit list the figure is coded on: the
# crosswalk row in force at the end of that day maps it (crosswalk.py).
OBSERVATION_COLUMNS = [
    "source_code",
    "ref_date",
    "list_date",
    "population",
    "concept",
    "flags",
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
    sources: list[dict[str, str | None]]  # name, url, licence
    downloads: list[DownloadRecord] = field(default_factory=list)
    # Known series breaks: {"before": year, "after": year, "en": note, "it": note}.
    breaks: list[dict[str, object]] = field(default_factory=list)
    # Units of the source that the map leaves out, with the reason: {"code", "name", "reason"}.
    not_shown: list[dict[str, str]] = field(default_factory=list)


class GeographyAdapter(Protocol):
    """A source of units, population, boundaries and a crosswalk for one geography scheme."""

    scheme: str  # "istat", "un", "nuts": the first part of every unit id
    scope: str  # "italy", "world", "europe": the map it feeds (ADR 0020)
    levels: list[str]  # every level of `units()`, finest first
    map_levels: list[str]  # the levels drawn on the map, coarsest first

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
        """Population by source unit and reference date (`OBSERVATION_COLUMNS`).

        `concept` is one of `CONCEPTS`; `flags` holds `FLAGS` joined by ";".
        """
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


@runtime_checkable
class CorrectionsSource(Protocol):
    """An adapter whose source says how much of each period's change was corrections (ADR 0036).

    Optional: only ISTAT has it. A correction is people added or removed
    when a census count or a registry clean-up was applied, rather than
    born, dead or moved.
    """

    def corrections(self) -> pd.DataFrame:
        """Corrections by source unit (`OBSERVATION_COLUMNS`), in `population`.

        Each row is dated on the observation that ends the period in which
        the correction was made: the corrections of 2020 are dated 1 January
        2021, so the change from the observation before to that one includes them.
        """
        ...


def join_flags(flags: Iterable[str]) -> str:
    """The table form of a set of flags: sorted, without repeats, joined by ";".

    Each item may itself be a joined string, so this also merges flag strings.
    """
    parts = {part for item in flags for part in item.split(";") if part}
    unknown = parts - set(FLAGS)
    if unknown:
        raise ValueError(f"Unknown flags {sorted(unknown)}; known flags are {FLAGS}")
    return ";".join(sorted(parts))


def split_flags(flags: str) -> list[str]:
    """The list form of a joined flag string ("" gives an empty list)."""
    return [part for part in flags.split(";") if part]

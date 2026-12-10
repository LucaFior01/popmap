"""The Europe adapter: NUTS regions from Eurostat, on GISCO's shapes (ADR 0022).

It serves the harmonisation core from the files `fetch.py` writes to the
scope's interim folder; it downloads nothing itself.

Units are identified by their NUTS code in the NUTS version of GISCO's
shapes: `nuts:2024:nuts3:ITC11`. Levels, finest first: NUTS 3, NUTS 2,
country, and Europe above them so that the core can check that nothing is
lost. NUTS 1 is skipped. Only NUTS 3 figures are read; the coarser levels
are their sums, which the validation step compares with Eurostat's own.

Eurostat already expresses its whole series in the current NUTS version,
so the crosswalk is one-to-one. Countries with no figure at all (Bosnia and
Herzegovina, Ukraine and Kosovo in 2026) are left out and listed.
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from popmap.adapter import CROSSWALK_COLUMNS, OBSERVATION_COLUMNS, UNIT_COLUMNS, SourceMetadata
from popmap.europe import fetch, gisco
from popmap.raw_cache import DownloadRecord

FIRST_YEAR = 2014  # the first year with nearly every NUTS 3 region (ADR 0022)
EUROPE_CODE = "EUROPE"
NUTS_LEVELS = {"nuts3": 3, "nuts2": 2, "country": 0}
# Eurostat's status codes (`e` estimated, `p` provisional, `b` break in series)
# and the flags they become (ADR 0024). Other codes are not expected.
STATUS_FLAGS = {"e": "estimate", "p": "estimate", "b": "break"}
EUROSTAT_LICENCE = (
    "Reuse authorised with acknowledgement of the source, Commission Decision 2011/833/EU "
    "(https://ec.europa.eu/eurostat/web/main/help/copyright-notice)"
)


class EuropeAdapterError(ValueError):
    """Eurostat's figures and GISCO's regions do not match up."""


def status_flags(status: str) -> str:
    """Eurostat's status letters ("bep") as a joined flag string ("break;estimate")."""
    unknown = set(status) - set(STATUS_FLAGS)
    if unknown:
        raise EuropeAdapterError(f"Unknown Eurostat status letters {sorted(unknown)}")
    return ";".join(sorted({STATUS_FLAGS[letter] for letter in status}))


class EuropeAdapter:
    """`GeographyAdapter` for the Europe scope, reading the interim outputs of `fetch.py`."""

    scheme = "nuts"
    scope = "europe"
    levels = ["nuts3", "nuts2", "country", "europe"]
    map_levels = ["country", "nuts2", "nuts3"]

    def __init__(self, interim_dir: Path) -> None:
        self.interim_dir = interim_dir

    def _sources(self) -> dict[str, object]:
        path = self.interim_dir / fetch.SOURCES_FILE
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing: run the Europe fetch step first.")
        content: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        return content

    def _shapes(self) -> gpd.GeoDataFrame:
        return gpd.read_parquet(self.interim_dir / fetch.SHAPES_TABLE)

    def eurostat(self) -> pd.DataFrame:
        """Eurostat's figures from `FIRST_YEAR`, every level.

        Columns `geo`, `year`, `population`, `status`.
        """
        table = pd.read_parquet(self.interim_dir / fetch.POPULATION_TABLE)
        return table[table["year"] >= FIRST_YEAR]

    def countries_shown(self) -> list[str]:
        """Countries with at least one NUTS 3 figure from `FIRST_YEAR`."""
        shapes = self._shapes()
        nuts3 = shapes[shapes["LEVL_CODE"] == 3]
        with_data = nuts3[nuts3["NUTS_ID"].isin(set(self.eurostat()["geo"]))]
        return sorted(set(with_data["CNTR_CODE"]))

    def eurostat_updated(self) -> str:
        """When Eurostat last updated the population table, for the manifest."""
        return str(self._sources()["eurostat_updated"])

    def reference_version(self) -> str:
        """The NUTS version of GISCO's shapes, for example "2024"."""
        return str(self._sources()["nuts_version"])

    def units(self) -> pd.DataFrame:
        """NUTS 3, NUTS 2 and countries of the countries shown, and Europe above them.

        Names are GISCO's Latin-script names (`NAME_LATN`); countries also
        get their English name.
        """
        shapes = self._shapes()
        shapes = shapes[shapes["CNTR_CODE"].isin(self.countries_shown())]
        frames = []
        for level, nuts_level in NUTS_LEVELS.items():
            rows = shapes[shapes["LEVL_CODE"] == nuts_level].sort_values("NUTS_ID")
            codes = rows["NUTS_ID"]
            parent = {
                "nuts3": codes.str[:-1],  # a NUTS 3 code is its NUTS 2 code plus one character
                "nuts2": rows["CNTR_CODE"],
                "country": pd.Series(EUROPE_CODE, index=rows.index),
            }[level]
            frames.append(
                pd.DataFrame(
                    {
                        "level": level,
                        "code": codes.to_numpy(),
                        "name": rows["NAME_LATN"].to_numpy(),
                        "name_en": rows["NAME_ENGL"].to_numpy() if level == "country" else None,
                        "name_it": None,
                        "parent_code": parent.to_numpy(),
                        "nuts2": codes.to_numpy() if level == "nuts2" else None,
                        "nuts3": codes.to_numpy() if level == "nuts3" else None,
                    }
                )
            )
        frames.append(
            pd.DataFrame(
                [
                    {
                        "level": "europe",
                        "code": EUROPE_CODE,
                        "name": "Europe",
                        "name_en": None,
                        "name_it": "Europa",
                        "parent_code": None,
                        "nuts2": None,
                        "nuts3": None,
                    }
                ]
            )
        )
        return pd.concat(frames, ignore_index=True)[UNIT_COLUMNS]

    def population(self) -> pd.DataFrame:
        """NUTS 3 figures on 1 January from `FIRST_YEAR`, flagged from Eurostat's status."""
        units = self.units()
        nuts3 = set(units.loc[units["level"] == "nuts3", "code"])
        rows = self.eurostat()
        rows = rows[rows["geo"].isin(nuts3)]
        dates = [f"{year}-01-01" for year in rows["year"]]
        return pd.DataFrame(
            {
                "source_code": rows["geo"].to_numpy(),
                "ref_date": dates,
                "list_date": dates,
                "population": rows["population"].astype("int64").to_numpy(),
                "concept": "resident",
                "flags": [status_flags(str(s)) for s in rows["status"]],
                "series": "eurostat",
            }
        )[OBSERVATION_COLUMNS]

    def crosswalk(self) -> pd.DataFrame:
        """Every NUTS 3 region onto itself: Eurostat back-casts to the current NUTS version."""
        units = self.units()
        codes = sorted(units.loc[units["level"] == "nuts3", "code"])
        return pd.DataFrame(
            {
                "source_code": codes,
                "valid_from": None,
                "valid_to": None,
                "ref_code": codes,
                "weight": 1.0,
                "method": "identity",
            }
        )[CROSSWALK_COLUMNS]

    def boundaries(self) -> dict[str, gpd.GeoDataFrame]:
        """Shapes of the map levels, in ETRS89-LAEA (EPSG:3035), columns `code` and `geometry`."""
        shapes = self._shapes()
        shapes = shapes[shapes["CNTR_CODE"].isin(self.countries_shown())]
        return {
            level: shapes.loc[shapes["LEVL_CODE"] == nuts_level, ["NUTS_ID", "geometry"]]
            .rename(columns={"NUTS_ID": "code"})
            .reset_index(drop=True)
            for level, nuts_level in NUTS_LEVELS.items()
        }

    def metadata(self) -> SourceMetadata:
        """Sources, licences, downloads, and the countries left out for lack of figures."""
        sources = self._sources()
        shapes = self._shapes()
        countries = shapes[shapes["LEVL_CODE"] == 0]
        shown = self.countries_shown()
        not_shown = [
            {
                "code": code,
                "name": name,
                "reason": f"Eurostat has no NUTS 3 figure from {FIRST_YEAR}",
            }
            for code, name in zip(countries["NUTS_ID"], countries["NAME_ENGL"], strict=True)
            if code not in shown
        ]
        downloads = sources["downloads"]
        assert isinstance(downloads, list)
        version = self.reference_version()
        return SourceMetadata(
            scheme=self.scheme,
            reference_version=version,
            population_concept="Resident population on 1 January",
            date_convention="1 January of each year",
            nuts_version=version,
            sources=[
                {
                    "name": "Eurostat demo_r_pjanaggr3",
                    "url": "https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table",
                    "licence": EUROSTAT_LICENCE,
                },
                {
                    "name": f"GISCO NUTS {version} boundaries, 1:20 million",
                    "url": "https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics",
                    "licence": gisco.LICENCE,
                },
            ],
            downloads=[DownloadRecord(**d) for d in downloads],
            not_shown=sorted(not_shown, key=lambda entry: entry["code"]),
        )

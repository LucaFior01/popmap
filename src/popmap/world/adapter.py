"""The World adapter: every country, from WPP, on Natural Earth's shapes (ADR 0021).

It serves the harmonisation core from the files `fetch.py` writes to the
scope's interim folder; it downloads nothing itself.

The units are WPP's countries and areas that have a shape, identified by
their ISO 3166 alpha-3 code: `un:<edition>:country:ITA`. Above them is one
unit, the world, so that the core can check that nothing is lost. The
crosswalk is almost one-to-one: a WPP area whose people Natural Earth draws
inside another country (Réunion inside France) is mapped into it, as listed
in `map_units.csv`.
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from popmap.adapter import CROSSWALK_COLUMNS, OBSERVATION_COLUMNS, UNIT_COLUMNS, SourceMetadata
from popmap.raw_cache import DownloadRecord
from popmap.world import fetch, natural_earth, wpp

EQUAL_EARTH = "EPSG:8857"  # equal-area, for areas and centroids (ADR 0023)
WORLD_CODE = "WORLD"


class WorldAdapterError(ValueError):
    """WPP's countries and the map's shapes do not match up as `map_units.csv` says."""


class WorldAdapter:
    """`GeographyAdapter` for the World scope, reading the interim outputs of `fetch.py`."""

    scheme = "un"
    scope = "world"
    levels = ["country", "world"]
    map_levels = ["country"]

    def __init__(
        self, interim_dir: Path, rules: list[natural_earth.MapUnitRule] | None = None
    ) -> None:
        self.interim_dir = interim_dir
        self.rules = natural_earth.read_rules() if rules is None else rules

    def _sources(self) -> dict[str, object]:
        path = self.interim_dir / fetch.SOURCES_FILE
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing: run the world fetch step first.")
        content: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        return content

    def _countries(self) -> pd.DataFrame:
        return pd.read_parquet(self.interim_dir / fetch.COUNTRIES_TABLE)

    def _shapes(self) -> gpd.GeoDataFrame:
        shapes = gpd.read_parquet(self.interim_dir / fetch.SHAPES_TABLE)
        return natural_earth.assign_units(shapes, self.rules)

    def reference_version(self) -> str:
        """The WPP edition, for example "2024"."""
        return str(self._sources()["wpp_edition"])

    def _codes(self) -> tuple[set[str], dict[str, str]]:
        """The map units, and where each shown WPP code goes.

        Raises `WorldAdapterError` when a WPP country has neither a shape nor
        a rule, or a shape has no WPP country: `map_units.csv` must then be
        updated, with a reason.
        """
        wpp_codes = set(self._countries()["iso3"])
        units = set(self._shapes()["unit"])
        into = {r.code: r.unit for r in self.rules if r.kind == "population_into"}
        not_shown = {r.code for r in self.rules if r.kind == "population_not_shown"}
        no_population = units - wpp_codes
        no_shape = wpp_codes - units - set(into) - not_shown
        if no_population or no_shape:
            raise WorldAdapterError(
                f"Shapes with no WPP country: {sorted(no_population)}; WPP countries with no "
                f"shape and no rule: {sorted(no_shape)}. Update map_units.csv (ADR 0021)."
            )
        target = {code: into.get(code, code) for code in wpp_codes - not_shown}
        return units, target

    def units(self) -> pd.DataFrame:
        """The countries, named after their largest shape, and the world above them."""
        shapes = self._shapes()
        shapes["area"] = shapes.geometry.to_crs(EQUAL_EARTH).area
        main = shapes.sort_values("area", ascending=False).drop_duplicates("unit")
        countries = pd.DataFrame(
            {
                "level": "country",
                "code": main["unit"].to_numpy(),
                "name": main["NAME_EN"].to_numpy(),
                "name_en": None,
                "name_it": main["NAME_IT"].to_numpy(),
                "parent_code": WORLD_CODE,
                "nuts2": None,
                "nuts3": None,
            }
        ).sort_values("code", ignore_index=True)
        world = pd.DataFrame(
            [
                {
                    "level": "world",
                    "code": WORLD_CODE,
                    "name": "World",
                    "name_en": None,
                    "name_it": "Mondo",
                    "parent_code": None,
                    "nuts2": None,
                    "nuts3": None,
                }
            ]
        )
        return pd.concat([countries, world], ignore_index=True)[UNIT_COLUMNS]

    def population(self) -> pd.DataFrame:
        """1 January of every year, for every WPP country that is shown."""
        _, target = self._codes()
        rows = self._countries()
        rows = rows[rows["iso3"].isin(target)]
        dates = [f"{year}-01-01" for year in rows["year"]]
        return pd.DataFrame(
            {
                "source_code": rows["iso3"].to_numpy(),
                "ref_date": dates,
                "list_date": dates,
                "population": rows["population"].to_numpy(),
                # WPP prefers de facto (present) counts as its inputs (WPP 2024
                # methodology report), so its series is not a resident population (ADR 0034).
                "concept": "present",
                "flags": ["projection" if p else "" for p in rows["projection"]],
                "series": f"wpp{self.reference_version()}",
            }
        )[OBSERVATION_COLUMNS]

    def crosswalk(self) -> pd.DataFrame:
        """Each shown WPP code onto its map unit, with weight 1, for all time."""
        _, target = self._codes()
        codes = sorted(target)
        return pd.DataFrame(
            {
                "source_code": codes,
                "valid_from": None,
                "valid_to": None,
                "ref_code": [target[c] for c in codes],
                "weight": 1.0,
                "method": ["identity" if target[c] == c else "merge" for c in codes],
            }
        )[CROSSWALK_COLUMNS]

    def boundaries(self) -> dict[str, gpd.GeoDataFrame]:
        """One shape per country (merged where `map_units.csv` says so), in Equal Earth."""
        shapes = self._shapes()[["unit", "geometry"]]
        merged = shapes.dissolve(by="unit", as_index=False).rename(columns={"unit": "code"})
        merged["geometry"] = merged.geometry.make_valid()
        return {"country": merged.to_crs(EQUAL_EARTH)}

    def metadata(self) -> SourceMetadata:
        """Sources, licences, downloads, and the WPP areas that have no shape."""
        sources = self._sources()
        names = self._countries().drop_duplicates("iso3").set_index("iso3")["name"]
        not_shown = [
            {"code": r.code, "name": str(names.get(r.code, r.code)), "reason": r.reason}
            for r in self.rules
            if r.kind == "population_not_shown"
        ]
        edition = self.reference_version()
        downloads = sources["downloads"]
        assert isinstance(downloads, list)
        return SourceMetadata(
            scheme=self.scheme,
            reference_version=edition,
            population_concept=(
                "Population on 1 January as modelled by the UN, mostly de facto (present) "
                "population; resident population where a country only counts that"
            ),
            date_convention="1 January of each year",
            nuts_version="",
            sources=[
                {
                    "name": f"UN World Population Prospects {edition}",
                    "url": wpp.SITE,
                    "licence": wpp.LICENCE,
                },
                {
                    "name": "Natural Earth admin-0 countries, 1:50m",
                    "url": "https://www.naturalearthdata.com/downloads/50m-cultural-vectors/",
                    "licence": natural_earth.LICENCE,
                },
            ],
            downloads=[DownloadRecord(**d) for d in downloads],
            not_shown=not_shown,
        )

"""The ISTAT adapter: Italy's municipalities, provinces (UTS) and regions (ADR 0001).

It serves the harmonisation core from the files that pipeline steps 1-3
write to `data/interim/`; it downloads nothing itself.

Which figures are used (SPEC section 5.1, ADR 0007):

- 2002 up to the year before the first POSAS file: the reconstruction,
  series "reconstruction". It is on one municipality list (1 January 2020).
- From the first POSAS year (2019): POSAS, series "posas". The reconstruction's
  overlapping years are left out here and only used by the validation step.

Each table's list date is not assumed but found by `match_list_date`, because
ISTAT is inconsistent about events that take effect on 1 January.
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from popmap import build_crosswalk as step3
from popmap import fetch_boundaries as step2
from popmap import fetch_population as step1
from popmap.adapter import OBSERVATION_COLUMNS, UNIT_COLUMNS, SourceMetadata
from popmap.crosswalk import match_list_date
from popmap.harmonise import to_reference
from popmap.istat import demo_site, sardinia_codes, situas
from popmap.istat.boundaries import BOUNDARIES_PAGE_URL
from popmap.raw_cache import DownloadRecord

COUNTRY_CODE = "IT"
COUNTRY_NAME = "Italia"
RECONSTRUCTION_LIST_YEAR = 2020  # the reconstruction is on the list of 1 January 2020
# ISTAT's legal notice (https://www.istat.it/note-legali/, read 4 December 2026):
# "unless otherwise stated", all content is CC BY 4.0. None of the pages used says otherwise.
ISTAT_LICENCE = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), source: ISTAT"


# The method change between the reconstruction (to 2018) and POSAS (from 2019),
# SPEC section 5.1. `before` and `after` are the two years either side.
SERIES_BREAKS: list[dict[str, object]] = [
    {
        "before": 2018,
        "after": 2019,
        "en": "From 2019 figures come from the permanent census; up to 2018 from ISTAT's "
        "intercensal reconstruction.",
        "it": "Dal 2019 i dati provengono dal censimento permanente; fino al 2018 dalla "
        "ricostruzione intercensuaria dell'ISTAT.",
    }
]


class IstatAdapter:
    """`GeographyAdapter` for ISTAT, reading the interim outputs of steps 1-3."""

    scheme = "istat"
    scope = "italy"
    levels = ["municipality", "province", "region", "country"]
    map_levels = ["region", "province"]

    def __init__(self, interim_dir: Path) -> None:
        self.interim_dir = interim_dir
        self._crosswalk: pd.DataFrame | None = None

    def _read(self, name: str) -> pd.DataFrame:
        path = self.interim_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing: run the earlier pipeline steps first.")
        return pd.read_parquet(path)

    def _layer(self, layer: str) -> gpd.GeoDataFrame:
        return gpd.read_parquet(self.interim_dir / step2.LAYER_FILES[layer])

    def reference_version(self) -> str:
        """The boundary file's date, written by `fetch_boundaries`."""
        return step3.reference_date(self.interim_dir)

    def units(self) -> pd.DataFrame:
        """Municipalities, UTS, regions and Italy, with names from the boundary file.

        A UTS gets a NUTS 3 code (a region a NUTS 2 code) only when the two
        cover the same municipalities, so the code can stand for the unit.
        Otherwise it is empty: the 8 Sardinian UTS of 2026 do not match NUTS
        2024 (ADR 0001), and Trentino-Alto Adige is two NUTS 2 regions.
        """
        municipalities = self._layer("municipalities").drop(columns="geometry")
        nuts = self._read(step3.REFERENCE_MUNICIPALITIES).set_index("code")[["nuts2", "nuts3"]]
        municipalities = municipalities.join(nuts, on="PRO_COM_T")

        def shared(column: str, by: str) -> pd.Series:
            """The NUTS code of each unit, where unit and NUTS region are the same territory."""
            values = municipalities.groupby(by)[column]
            units_per_region = municipalities.groupby(column)[by].nunique()
            code = values.first()
            same = (values.nunique() == 1) & code.map(units_per_region).eq(1)
            return code.where(same)

        provinces = self._layer("provinces").drop(columns="geometry")
        regions = self._layer("regions").drop(columns="geometry")
        frames = [
            pd.DataFrame(
                {
                    "level": "municipality",
                    "code": municipalities["PRO_COM_T"],
                    "name": municipalities["COMUNE"],
                    "name_en": None,
                    "name_it": None,
                    "parent_code": municipalities["COD_UTS"],
                    "nuts2": municipalities["nuts2"],
                    "nuts3": municipalities["nuts3"],
                }
            ),
            pd.DataFrame(
                {
                    "level": "province",
                    "code": provinces["COD_UTS"],
                    "name": provinces["DEN_UTS"],
                    "name_en": None,
                    "name_it": None,
                    "parent_code": provinces["COD_REG"],
                    "nuts2": provinces["COD_UTS"].map(shared("nuts2", "COD_UTS")),
                    "nuts3": provinces["COD_UTS"].map(shared("nuts3", "COD_UTS")),
                }
            ),
            pd.DataFrame(
                {
                    "level": "region",
                    "code": regions["COD_REG"],
                    "name": regions["DEN_REG"],
                    "name_en": None,  # English names are in site/i18n/region-names.en.json
                    "name_it": None,
                    "parent_code": COUNTRY_CODE,
                    "nuts2": regions["COD_REG"].map(shared("nuts2", "COD_REG")),
                    "nuts3": None,
                }
            ),
            pd.DataFrame(
                [
                    {
                        "level": "country",
                        "code": COUNTRY_CODE,
                        "name": COUNTRY_NAME,
                        "name_en": "Italy",
                        "name_it": None,
                        "parent_code": None,
                        "nuts2": None,
                        "nuts3": None,
                    }
                ]
            ),
        ]
        return pd.concat(frames, ignore_index=True)[UNIT_COLUMNS]

    def crosswalk(self) -> pd.DataFrame:
        """The crosswalk written by `build_crosswalk`."""
        if self._crosswalk is None:
            self._crosswalk = self._read(step3.CROSSWALK_TABLE)
        return self._crosswalk

    def population(self) -> pd.DataFrame:
        """Reconstruction years before the first POSAS year, then every POSAS year."""
        posas = self._read(step1.POSAS_TABLE)
        reconstruction = self._read(step1.RECONSTRUCTION_TABLE)
        first_posas = int(posas["year"].min())

        frames = []
        list_date = match_list_date(
            self.crosswalk(), set(reconstruction["municipality_code"]), RECONSTRUCTION_LIST_YEAR
        )
        early = reconstruction[reconstruction["year"] < first_posas]
        frames.append(observations(early, list_date, "reconstruction", is_estimate=False))
        for year, table in posas.groupby("year"):
            list_date = match_list_date(
                self.crosswalk(), set(table["municipality_code"]), int(str(year))
            )
            frames.append(observations(table, list_date, "posas"))
        return pd.concat(frames, ignore_index=True)[OBSERVATION_COLUMNS]

    def reconstruction_overlap(self) -> pd.DataFrame:
        """The years in both the reconstruction and POSAS, from both, on reference municipalities.

        Columns: `ref_code`, `year`, `reconstruction`, `posas`. For the
        validation step's per-municipality join check (SPEC section 5.1).
        """
        posas = self._read(step1.POSAS_TABLE)
        reconstruction = self._read(step1.RECONSTRUCTION_TABLE)
        years = sorted(set(posas["year"]) & set(reconstruction["year"]))
        list_date = match_list_date(
            self.crosswalk(), set(reconstruction["municipality_code"]), RECONSTRUCTION_LIST_YEAR
        )
        sides = {}
        for name, table in (("reconstruction", reconstruction), ("posas", posas)):
            parts = []
            for year in years:
                rows = table[table["year"] == year]
                date = (
                    list_date
                    if name == "reconstruction"
                    else match_list_date(self.crosswalk(), set(rows["municipality_code"]), year)
                )
                parts.append(observations(rows, date, name, is_estimate=False))
            mapped = to_reference(pd.concat(parts, ignore_index=True), self.crosswalk())
            sides[name] = mapped.set_index(["ref_code", "ref_date"])["population"]
        both = pd.concat(sides, axis=1).reset_index()
        both["year"] = both["ref_date"].str[:4].astype("int64")
        return both[["ref_code", "year", "reconstruction", "posas"]]

    def boundaries(self) -> dict[str, gpd.GeoDataFrame]:
        """Municipality, province and region shapes in UTM 32N, columns `code` and `geometry`."""
        result = {}
        for level, layer, key in (
            ("municipality", "municipalities", "PRO_COM_T"),
            ("province", "provinces", "COD_UTS"),
            ("region", "regions", "COD_REG"),
        ):
            frame = self._layer(layer)
            result[level] = frame[[key, "geometry"]].rename(columns={key: "code"})
        return result

    def metadata(self) -> SourceMetadata:
        """Sources, their licence and the downloaded files."""
        downloads = []
        for name in (step1.DOWNLOADS_LIST, step2.DOWNLOADS_LIST, step3.DOWNLOADS_LIST):
            path = self.interim_dir / name
            downloads += [DownloadRecord(**e) for e in json.loads(path.read_text(encoding="utf-8"))]
        pages = {
            "ISTAT POSAS": demo_site.POS_PAGE_URL,
            "ISTAT reconstruction 2002-2019": demo_site.RIC_PAGE_URL,
            "ISTAT boundaries": BOUNDARIES_PAGE_URL,
            "ISTAT SITUAS": situas.SITUAS_URL,
            "ISTAT Sardinian codes": sardinia_codes.CODES_PAGE_URL,
        }
        sources: list[dict[str, str | None]] = [
            {"name": name, "url": url, "licence": ISTAT_LICENCE} for name, url in pages.items()
        ]
        return SourceMetadata(
            scheme=self.scheme,
            reference_version=self.reference_version(),
            population_concept="Resident population on 1 January",
            date_convention="1 January of each year",
            nuts_version=situas.NUTS_VERSION,
            sources=sources,
            downloads=downloads,
            breaks=SERIES_BREAKS,
        )


def observations(
    table: pd.DataFrame, list_date: str, series: str, is_estimate: bool | None = None
) -> pd.DataFrame:
    """Turn a step-1 table (`municipality_code`, `year`, `population`, ...) into observations.

    ISTAT counts resident population. A provisional year (`is_estimate`) gets
    the flag "estimate".
    """
    return pd.DataFrame(
        {
            "source_code": table["municipality_code"].to_numpy(),
            "ref_date": [f"{year}-01-01" for year in table["year"]],
            "list_date": list_date,
            "population": table["population"].astype("int64").to_numpy(),
            "concept": "resident",
            "flags": [
                "estimate" if flag else ""
                for flag in (
                    table["is_estimate"] if is_estimate is None else [is_estimate] * len(table)
                )
            ],
            "series": series,
        }
    )

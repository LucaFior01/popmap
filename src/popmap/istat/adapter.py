"""The ISTAT adapter: Italy's municipalities, provinces (UTS) and regions (ADR 0001).

It serves the harmonisation core from the files that pipeline steps 1-3
write to `data/interim/`; it downloads nothing itself.

Which figures are used (SPEC section 5.1, ADR 0007):

- 2002 up to the year before the first POSAS file: the reconstruction,
  series "reconstruction". It is on one municipality list (1 January 2020).
- From the first POSAS year (2019): POSAS, series "posas". The reconstruction's
  overlapping years are left out here and only used by the validation step.
- 1982-2001: ISTAT's intercensal reconstructions 1982-1991 and 1992-2001,
  series "reconstruction", on 1 January (ADR 0016). Each is on the
  municipality list of a census day, read from the tables that
  `popmap fetch-intercensal` keeps in the repository.
- Before 1982: the censuses of 1951 to 1981, series "census", each dated on
  its census day (ADR 0014). They are on the same municipality list as the
  2002-2019 reconstruction, read from the table that `popmap fetch-census`
  keeps in the repository. The 1991 and 2001 censuses are in that table
  too, but on the map 1 January of those years stands for them; the
  validation step still compares them with the yearly figures.

Each table's list date is not assumed but found by `match_list_date`, because
ISTAT is inconsistent about events that take effect on 1 January.

Beside the populations, the adapter reports ISTAT's census and registry
corrections from the yearly demographic balance (ADR 0036): the
corrections of year Y are dated 1 January Y+1, the observation that ends
the period they were made in.
"""

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from popmap import build_crosswalk as step3
from popmap import fetch_boundaries as step2
from popmap import fetch_population as step1
from popmap.adapter import OBSERVATION_COLUMNS, UNIT_COLUMNS, SourceMetadata
from popmap.crosswalk import CrosswalkError, codes_in_force, match_list_date
from popmap.harmonise import to_reference
from popmap.istat import census, demo_site, intercensal, sardinia_codes, situas
from popmap.istat.boundaries import BOUNDARIES_PAGE_URL
from popmap.raw_cache import DownloadRecord

COUNTRY_CODE = "IT"
COUNTRY_NAME = "Italia"
RECONSTRUCTION_LIST_YEAR = 2020  # the reconstruction is on the list of 1 January 2020
# ISTAT's legal notice (https://www.istat.it/note-legali/, read 4 December 2026):
# "unless otherwise stated", all content is CC BY 4.0. None of the pages used says otherwise.
ISTAT_LICENCE = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), source: ISTAT"


# Changes of source or method, SPEC section 5.1. `before` and `after` are
# the two years either side.
SERIES_BREAKS: list[dict[str, object]] = [
    {
        "before": 1981,
        "after": 1982,
        "en": "Up to 1981 figures are census counts on census day (October or November); "
        "from 1982 they are ISTAT's estimates for 1 January.",
        "it": "Fino al 1981 i dati sono conteggi del censimento alla data del censimento "
        "(ottobre o novembre); dal 1982 sono stime dell'ISTAT al 1° gennaio.",
    },
    {
        "before": 1991,
        "after": 1992,
        "en": "Up to 1991 figures come from ISTAT's 1982-1991 reconstruction, from 1992 from "
        "its 1992-2001 reconstruction. The first does not quite meet the 1991 census in a "
        "few provinces (Lodi 3% below it, Crotone 2% above).",
        "it": "Fino al 1991 i dati provengono dalla ricostruzione ISTAT 1982-1991, dal 1992 "
        "da quella 1992-2001. La prima non coincide del tutto con il censimento del 1991 "
        "in alcune province (Lodi 3% sotto, Crotone 2% sopra).",
    },
    {
        "before": 2018,
        "after": 2019,
        "en": "Up to 2019 ISTAT's reconstruction spreads the 2011 census correction smoothly "
        "over the years; from 2019 each year's change also includes that year's census and "
        "registry corrections, which can be 1% or more in one year.",
        "it": "Fino al 2019 la ricostruzione dell'ISTAT distribuisce la correzione del "
        "censimento 2011 in modo uniforme negli anni; dal 2019 la variazione di ogni anno "
        "comprende anche le correzioni censuarie e anagrafiche di quell'anno, che possono "
        "superare l'1% in un solo anno.",
    },
]


class IstatAdapter:
    """`GeographyAdapter` for ISTAT, reading the interim outputs of steps 1-3."""

    scheme = "istat"
    scope = "italy"
    levels = ["municipality", "province", "region", "country"]
    map_levels = ["region", "province"]

    def __init__(
        self,
        interim_dir: Path,
        census_dir: Path = census.CENSUS_DIR,
        intercensal_dir: Path = intercensal.INTERCENSAL_DIR,
    ) -> None:
        self.interim_dir = interim_dir
        self.census_dir = census_dir
        self.intercensal_dir = intercensal_dir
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
        """Census years, reconstruction years before the first POSAS year, every POSAS year."""
        posas = self._read(step1.POSAS_TABLE)
        reconstruction = self._read(step1.RECONSTRUCTION_TABLE)
        first_posas = int(posas["year"].min())

        frames = [self.census_observations(before=intercensal.FIRST_YEAR)]
        frames += [self.intercensal_observations(period) for period in intercensal.PERIODS]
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

    def census_observations(self, before: int | None = None) -> pd.DataFrame:
        """The census years as observations dated on each census day (ADR 0014).

        Only years before `before`, if given: the map uses the censuses
        before the yearly figures start, the validation step all of them.
        ISTAT re-expressed them on a recent municipality list; which one is
        found like the reconstruction's, which the census table matches.
        """
        table, _ = census.read_census(self.census_dir)
        if before is not None:
            table = table[table["year"] < before].reset_index(drop=True)
        list_date = match_list_date(
            self.crosswalk(), set(table["municipality_code"]), RECONSTRUCTION_LIST_YEAR
        )
        result = observations(table, list_date, "census", is_estimate=False)
        result["ref_date"] = table["year"].map(census.CENSUS_DATES).to_numpy()
        return result

    def intercensal_observations(self, period: intercensal.Period) -> pd.DataFrame:
        """One intercensal reconstruction (1982-1991 or 1992-2001) as 1 January observations.

        Its municipalities must be exactly those in force at the end of the
        period's list date (ADR 0016); anything else means the table is not
        on the list it is said to be on, and the crosswalk would misplace people.
        """
        table = intercensal.read_period(period, self.intercensal_dir)
        expected = set(codes_in_force(self.crosswalk(), period.list_date)["source_code"])
        found = set(table["municipality_code"])
        if found != expected:
            raise intercensal.IntercensalFormatError(
                f"The {period.name} reconstruction is not on the list of {period.list_date}: "
                f"only in the table {sorted(found - expected)[:5]}, "
                f"only in the list {sorted(expected - found)[:5]}"
            )
        return observations(table, period.list_date, "reconstruction", is_estimate=False)

    def corrections(self) -> pd.DataFrame:
        """Census and registry corrections of each balance year, dated on the next 1 January.

        Only years whose next 1 January is on the map: the latest balance is
        provisional and has no corrections yet (0), which is also what the
        estimate for the next 1 January contains.
        """
        return self._balance_observations("correction", next_year=True)

    def balance_ends(self) -> pd.DataFrame:
        """The balance's population on 31 December of each year, dated on the next 1 January.

        For the validation step: it must equal POSAS of that 1 January, or
        the corrections would be attached to the wrong periods.
        """
        return self._balance_observations("end", next_year=True)

    def _balance_observations(self, column: str, next_year: bool) -> pd.DataFrame:
        balance = self._read(step1.BALANCE_TABLE)
        last_posas = int(self._read(step1.POSAS_TABLE)["year"].max())
        frames = []
        for year, table in balance.groupby("year"):
            year = int(str(year))
            date_year = year + 1 if next_year else year
            if date_year > last_posas:
                continue
            frame = table.rename(columns={column: "population"}).assign(year=date_year)
            list_date = self._balance_list_date(set(table["municipality_code"]), year)
            frames.append(observations(frame, list_date, "balance", is_estimate=False))
        return pd.concat(frames, ignore_index=True)[OBSERVATION_COLUMNS]

    def _balance_list_date(self, codes: set[str], year: int) -> str:
        """The municipality list of a balance year: the one at its end, or else at its start."""
        try:
            return match_list_date(self.crosswalk(), codes, year + 1)
        except CrosswalkError:
            return match_list_date(self.crosswalk(), codes, year)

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
        downloads.append(census.read_census(self.census_dir)[1])
        downloads += intercensal.read_downloads(self.intercensal_dir)
        pages = {
            "ISTAT POSAS": demo_site.POS_PAGE_URL,
            "ISTAT reconstruction 2002-2019": demo_site.RIC_PAGE_URL,
            "ISTAT censuses 1951-2001 (SDMX)": census.census_url(),
            "ISTAT reconstruction 1982-1991": demo_site.RIC82_PAGE_URL,
            "ISTAT reconstruction 1992-2001 (SDMX)": intercensal.url_1992_2001(),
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
            population_concept="Resident population",
            date_convention="Census day for 1951-1981, 1 January from 1982",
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

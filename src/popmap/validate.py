"""Pipeline step 5: check the harmonised data, and fail the run if any check fails (SPEC 7, 9).

Checks on the real data, each reported with its details:

- `hierarchy`: for every year, provinces sum to their region and regions
  to Italy (SPEC section 9).
- `reconstruction_overlap`: where the reconstruction and POSAS both have a
  year (2019), they are equal for every reference municipality (SPEC 5.1).
- `census_join`: every province's census count of 1981, 1991 and 2001 is
  close to its figure for 1 January of the next year, 2 to 3 months later
  (ADRs 0015, 0016): within 1%, or 3% after 1981, where ISTAT's 1982-1991
  reconstruction starts up to 2.3% from the census (Lodi). A bigger gap
  would mean a table landed on the wrong municipalities.
- `balance_join`: ISTAT's demographic balance of each year ends, in every
  province, on the population of the next 1 January (ADR 0036). Otherwise
  its census and registry corrections would be attached to the wrong
  periods or units.
- `nuts_nesting`: outside Sardinia, every province is one NUTS 3 region of
  its own (ADR 0003), so the Eurostat comparison is like for like.
- `eurostat_provinces`: every province outside Sardinia against its NUTS 3
  region, for every year from 2002 to Eurostat's latest, within 0.1% (ADR 0003).
  Eurostat's values are first adjusted for the transfers in `TRANSFERS`,
  which Eurostat does not back-cast (ADR 0010).
- `eurostat_sardinia`: Sardinia's regional total against the sum of its NUTS
  3 regions, within 0.1%. Its 8 provinces of 2026 are not NUTS 3 regions.

The tolerance is never loosened here: a failure goes to the owner with the
report (ADR 0003). The report, `data/interim/validation_report.json`, is
written whether or not the checks pass, since it is what the owner reads.

Two harmonisation properties are not repeated here because `harmonise`
checks them on every run: weights sum to 1 and national totals are kept.
The metric properties (index, round trip, annualised rate) belong to the
metrics module, and the TopoJSON one to `export`.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from popmap import eurostat
from popmap.harmonise import HARMONISED_TABLE, aggregate, to_reference
from popmap.http import ThrottledClient
from popmap.istat.adapter import IstatAdapter
from popmap.manifest import downloads_to_json
from popmap.raw_cache import store, utc_now_iso

EUROSTAT_TOLERANCE = 0.001  # 0.1% per unit and year, ADR 0003
# Census year -> largest change allowed to 1 January of the next year (ADRs 0015, 0016).
CENSUS_JOIN_TOLERANCE = {1981: 0.03, 1991: 0.01, 2001: 0.01}
FIRST_EUROSTAT_YEAR = 2002  # complete for Italy from 2002 (ADR 0003)
SARDINIA = "20"  # ISTAT region code
REPORT = "validation_report.json"  # the name the export step reads (export.REPORT)
EUROSTAT_SOURCE = {
    "name": "Eurostat demo_r_pjanaggr3 (validation only)",
    "url": "https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjanaggr3/default/table",
    "licence": "Reuse authorised with acknowledgement of the source, Commission Decision "
    "2011/833/EU (https://ec.europa.eu/eurostat/web/main/help/copyright-notice)",
}


@dataclass(frozen=True)
class Transfer:
    """Municipalities that changed NUTS 3 region and that Eurostat counts where they were.

    Eurostat counts them in `from_nuts3` up to and including `last_year_in_old`;
    the pipeline counts them in their 2026 province in every year (ADR 0001).
    """

    names: str
    municipalities: tuple[str, ...]  # reference municipality codes
    from_nuts3: str
    to_nuts3: str
    last_year_in_old: int


# Every transfer Eurostat does not back-cast, as listed in ADR 0010. Adding
# one needs an update to that ADR, approved by the owner.
TRANSFERS = [
    Transfer("Montecopiolo and Sassofeltrio", ("099030", "099031"), "ITI31", "ITH59", 2021),
]
DOWNLOADS_LIST = "validation_downloads.json"


class ValidationError(ValueError):
    """At least one check failed; the message summarises, the report has the details."""


@dataclass
class CheckResult:
    """One check's outcome. `details` lists what failed (or what was excluded)."""

    name: str
    passed: bool
    summary: str
    details: list[dict[str, Any]] = field(default_factory=list)


def check_hierarchy(table: pd.DataFrame, units: pd.DataFrame) -> CheckResult:
    """Every unit's population equals the sum of its children's, every year."""
    parents = units.set_index(["level", "code"])["parent_code"]
    problems: list[dict[str, Any]] = []
    pairs = [("municipality", "province"), ("province", "region"), ("region", "country")]
    for child, parent in pairs:
        rows = table[table["level"] == child]
        sums = rows.groupby([rows["code"].map(parents.loc[child]), "year"])["population"].sum()
        actual = table[table["level"] == parent].set_index(["code", "year"])["population"]
        joined = pd.concat({"children": sums, "unit": actual}, axis=1)
        wrong = joined[joined["children"] != joined["unit"]].rename_axis(["code", "year"])
        problems += json_records(wrong.reset_index().assign(level=parent))
    years = table["year"].nunique()
    return CheckResult(
        "hierarchy",
        not problems,
        f"{len(problems)} unit-years where children do not add up, over {years} years",
        problems[:50],
    )


def check_overlap(overlap: pd.DataFrame) -> CheckResult:
    """Both series agree exactly where they overlap."""
    wrong = overlap[overlap["reconstruction"] != overlap["posas"]]
    years = sorted(overlap["year"].unique().tolist())
    return CheckResult(
        "reconstruction_overlap",
        wrong.empty,
        f"{len(wrong)} of {len(overlap)} municipalities differ in {years}",
        json_records(wrong.head(50)),
    )


def check_census_join(table: pd.DataFrame, census_table: pd.DataFrame) -> CheckResult:
    """Each province's census count is close to its 1 January figure a few months later.

    `table` is the harmonised table, `census_table` the census years
    harmonised the same way, including those the map leaves out (ADR 0016).
    """

    def by_province(frame: pd.DataFrame) -> pd.DataFrame:
        provinces = frame[frame["level"] == "province"]
        return provinces.pivot(index="code", columns="year", values="population")

    yearly, counted = by_province(table), by_province(census_table)
    details: list[dict[str, Any]] = []
    largest: dict[int, float] = {}
    for census_year, tolerance in CENSUS_JOIN_TOLERANCE.items():
        if census_year not in counted.columns or census_year + 1 not in yearly.columns:
            continue  # only small test tables lack a year; the real data has them all
        change = yearly[census_year + 1] / counted[census_year] - 1
        largest[census_year] = float(change.abs().max())
        details += [
            {
                "code": code,
                "census": census_year,
                "census_count": int(counted.loc[code, census_year]),
                "january_next_year": int(yearly.loc[code, census_year + 1]),
                "tolerance": tolerance,
            }
            for code in change.index[change.abs() > tolerance]
        ]
    if not largest:
        return CheckResult(
            "census_join", True, "not applicable: no census and next year to compare"
        )
    summary = ", ".join(f"{year} {value:.2%}" for year, value in largest.items())
    return CheckResult(
        "census_join",
        not details,
        f"{len(details)} province-joins change by more than their tolerance from a census to "
        f"1 January of the next year (largest change after each census: {summary})",
        details,
    )


def census_on_reference(adapter: IstatAdapter, units: pd.DataFrame) -> pd.DataFrame:
    """Every census year, harmonised like the map's figures, for `check_census_join`."""
    reference = to_reference(adapter.census_observations(), adapter.crosswalk())
    return aggregate(reference, units, adapter.scheme, adapter.reference_version(), adapter.levels)


def check_balance_join(table: pd.DataFrame, ends: pd.DataFrame) -> CheckResult:
    """Each province's balance ends on its population of the next 1 January.

    `ends` is the balance's 31 December population, harmonised like the
    populations and dated on the next 1 January (`IstatAdapter.balance_ends`).
    """
    key = ["unit_id", "ref_date"]
    balance = ends[ends["level"] == "province"].set_index(key)["population"]
    january = table[table["level"] == "province"].set_index(key)["population"]
    joined = pd.concat({"balance": balance, "january": january}, axis=1, join="inner")
    wrong = joined[joined["balance"] != joined["january"]].reset_index()
    dates = sorted(joined.index.get_level_values("ref_date").unique())
    return CheckResult(
        "balance_join",
        wrong.empty and len(joined) == len(balance),
        f"{len(wrong)} of {len(balance)} province-years where the balance does not end on "
        f"the next 1 January ({', '.join(d[:4] for d in dates) or 'no years'})",
        json_records(wrong.head(50)),
    )


def provinces_outside_sardinia(units: pd.DataFrame) -> pd.DataFrame:
    """Province rows of `units` whose region is not Sardinia."""
    provinces = units[units["level"] == "province"]
    return provinces[provinces["parent_code"] != SARDINIA]


def check_nuts_nesting(units: pd.DataFrame) -> CheckResult:
    """Outside Sardinia every province has its own NUTS 3 code."""
    provinces = provinces_outside_sardinia(units)
    missing = provinces[provinces["nuts3"].isna()]
    shared = provinces[provinces["nuts3"].notna() & provinces["nuts3"].duplicated(keep=False)]
    bad = pd.concat([missing, shared])
    return CheckResult(
        "nuts_nesting",
        bad.empty,
        f"{len(bad)} of {len(provinces)} provinces outside Sardinia are not one NUTS 3 region",
        json_records(bad[["code", "name", "nuts3"]]),
    )


def compare_with_eurostat(
    istat: pd.DataFrame, eurostat_values: pd.DataFrame, keys: list[str]
) -> pd.DataFrame:
    """Join ISTAT (`population`) and Eurostat (`eurostat`) on `keys` + `year`, with differences.

    A year present on one side only shows as a missing value, and fails.
    """
    joined = istat.merge(eurostat_values, on=[*keys, "year"], how="outer")
    joined["difference"] = joined["population"] - joined["eurostat"]
    joined["relative"] = joined["difference"] / joined["eurostat"]
    joined["fails"] = joined["relative"].isna() | (joined["relative"].abs() > EUROSTAT_TOLERANCE)
    return joined


def json_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """JSON-friendly rows: missing values as None, relative differences as percentages."""
    frame = frame.astype(object).where(frame.notna(), None)
    rows = [{str(key): value for key, value in row.items()} for row in frame.to_dict("records")]
    for row in rows:
        if row.get("relative") is not None:
            row["relative"] = f"{row['relative']:+.3%}"
    return rows


def adjust_for_transfers(
    table: pd.DataFrame, values: pd.DataFrame, transfers: list[Transfer]
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Move each transfer's people from its old NUTS 3 region to its new one, in Eurostat.

    The number moved is the municipalities' harmonised population, computed
    by the pipeline, never a typed-in figure. Returns the adjusted values and
    one line per transfer and year, for the report (ADR 0010).
    """
    values = values.copy()
    adjustments: list[dict[str, Any]] = []
    municipalities = table[table["level"] == "municipality"]
    for transfer in transfers:
        rows = municipalities[
            municipalities["code"].isin(transfer.municipalities)
            & (municipalities["year"] <= transfer.last_year_in_old)
        ]
        moved = rows.groupby("year")["population"].sum()
        for year, people in moved.items():
            values.loc[
                (values["geo"] == transfer.from_nuts3) & (values["year"] == year), "population"
            ] -= people
            values.loc[
                (values["geo"] == transfer.to_nuts3) & (values["year"] == year), "population"
            ] += people
            adjustments.append(
                {
                    "transfer": transfer.names,
                    "from": transfer.from_nuts3,
                    "to": transfer.to_nuts3,
                    "year": int(str(year)),
                    "people_moved": int(people),
                }
            )
    return values, adjustments


def check_eurostat_provinces(
    table: pd.DataFrame,
    units: pd.DataFrame,
    values: pd.DataFrame,
    years: range,
    transfers: list[Transfer] | None = None,
) -> CheckResult:
    """Each province outside Sardinia against its NUTS 3 region (ADRs 0003 and 0010).

    Eurostat is first adjusted for `transfers` (default `TRANSFERS`); the
    adjustments are listed after any failing rows in `details`.
    """
    values, adjustments = adjust_for_transfers(
        table, values, TRANSFERS if transfers is None else transfers
    )
    provinces = provinces_outside_sardinia(units)[["code", "name", "nuts3"]]
    istat = table[(table["level"] == "province") & table["year"].isin(years)]
    istat = istat.merge(provinces, on="code")[["code", "name", "nuts3", "year", "population"]]
    nuts = values[values["geo"].isin(set(provinces["nuts3"])) & values["year"].isin(years)]
    nuts = nuts.rename(columns={"geo": "nuts3", "population": "eurostat"})[
        ["nuts3", "year", "eurostat"]
    ]
    joined = compare_with_eurostat(istat, nuts, ["nuts3"])
    failing = joined[joined["fails"]].drop(columns="fails")
    return CheckResult(
        "eurostat_provinces",
        failing.empty,
        f"{len(failing)} of {len(joined)} province-years outside Sardinia differ from Eurostat "
        f"by more than {EUROSTAT_TOLERANCE:.1%} ({years.start}-{years.stop - 1}), after "
        f"{len(adjustments)} transfer adjustments (ADR 0010)",
        json_records(failing.sort_values(["code", "year"]))
        + [{"adjustment": a} for a in adjustments if a["year"] in years],
    )


def check_eurostat_sardinia(
    table: pd.DataFrame, units: pd.DataFrame, values: pd.DataFrame, years: range
) -> CheckResult:
    """Sardinia's total against the sum of its NUTS 3 regions; its provinces listed as excluded."""
    municipalities = units[units["level"] == "municipality"]
    provinces = units[(units["level"] == "province") & (units["parent_code"] == SARDINIA)]
    nuts3 = set(municipalities.loc[municipalities["parent_code"].isin(provinces["code"]), "nuts3"])
    istat = table[(table["level"] == "region") & (table["code"] == SARDINIA)]
    istat = istat[istat["year"].isin(years)][["year", "population"]].assign(region=SARDINIA)
    nuts = values[values["geo"].isin(nuts3) & values["year"].isin(years)]
    summed = nuts.groupby("year", as_index=False).agg(eurostat=("population", "sum"))
    summed = summed.assign(region=SARDINIA)
    joined = compare_with_eurostat(istat, summed, ["region"])
    failing = joined[joined["fails"]].drop(columns="fails")
    excluded = json_records(provinces[["code", "name"]])
    return CheckResult(
        "eurostat_sardinia",
        failing.empty,
        f"Sardinia against {sorted(nuts3)}: {len(failing)} of {len(joined)} years differ by more "
        f"than {EUROSTAT_TOLERANCE:.1%}; its {len(excluded)} provinces are excluded from the "
        "province check",
        json_records(failing) + [{"excluded_province": p} for p in excluded],
    )


@dataclass
class ValidationReport:
    """Everything the owner needs to judge a run."""

    reference_version: str
    eurostat_updated: str
    eurostat_years: str
    not_compared_with_eurostat: list[int]
    checks: list[CheckResult]

    @property
    def passed(self) -> bool:
        """True when every check passed."""
        return all(check.passed for check in self.checks)

    def summary(self) -> str:
        """One line per check, for the run log."""
        return "\n".join(
            f"  {'ok  ' if c.passed else 'FAIL'} {c.name}: {c.summary}" for c in self.checks
        )


def balance_ends(adapter: IstatAdapter, units: pd.DataFrame) -> pd.DataFrame:
    """The balance's 31 December populations on the reference geography, every level."""
    reference = to_reference(adapter.balance_ends(), adapter.crosswalk())
    return aggregate(reference, units, adapter.scheme, adapter.reference_version(), adapter.levels)


def validate(
    client: ThrottledClient,
    cache_dir: Path,
    interim_dir: Path,
    now: Callable[[], str] = utc_now_iso,
    adapter: IstatAdapter | None = None,
) -> ValidationReport:
    """Run every check, write the report, and raise `ValidationError` if any failed.

    `adapter` defaults to one reading `interim_dir` and the tables kept in
    the repository; tests pass one reading their own copies.
    """
    adapter = adapter or IstatAdapter(interim_dir)
    table = pd.read_parquet(interim_dir / HARMONISED_TABLE)
    units = adapter.units()

    download = store(client.get(eurostat.DATA_URL).content, eurostat.DATA_URL, cache_dir, now())
    updated, values = eurostat.parse_jsonstat(download.path.read_text(encoding="utf-8"))
    italian_nuts3 = set(units.loc[units["level"] == "municipality", "nuts3"].dropna())
    values = values[values["geo"].isin(italian_nuts3)]
    last = int(values["year"].max())
    years = range(FIRST_EUROSTAT_YEAR, last + 1)

    report = ValidationReport(
        reference_version=adapter.reference_version(),
        eurostat_updated=updated,
        eurostat_years=f"{years.start}-{last}",
        not_compared_with_eurostat=sorted(int(y) for y in table["year"].unique() if y > last),
        checks=[
            check_hierarchy(table, units),
            check_overlap(adapter.reconstruction_overlap()),
            check_census_join(table, census_on_reference(adapter, units)),
            check_balance_join(table, balance_ends(adapter, units)),
            check_nuts_nesting(units),
            check_eurostat_provinces(table, units, values, years),
            check_eurostat_sardinia(table, units, values, years),
        ],
    )
    interim_dir.mkdir(parents=True, exist_ok=True)
    content = asdict(report) | {"passed": report.passed, "sources": [EUROSTAT_SOURCE]}
    (interim_dir / REPORT).write_text(
        json.dumps(content, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    (interim_dir / DOWNLOADS_LIST).write_text(
        json.dumps(downloads_to_json([download.record]), indent=2) + "\n", encoding="utf-8"
    )
    if not report.passed:
        raise ValidationError(
            f"Validation failed; details in {interim_dir / REPORT}:\n{report.summary()}"
        )
    return report

"""Pipeline step 4: put every year's population on the reference geography (SPEC section 7).

The core is source-agnostic: it only sees what a `GeographyAdapter` returns
(SPEC section 4.3).

1. `to_reference`: each observation is matched to the crosswalk row of its
   code that was in force on its `list_date`, multiplied by the weight and
   summed by reference municipality and date. Two properties are checked on
   every run and fail it if broken (SPEC section 9): every observation is
   mapped exactly once with weights summing to 1, and the national total of
   every date is the same before and after.
2. `aggregate`: reference municipalities are summed up the hierarchy given
   by `units()`: province, region, country.

The output, `data/interim/population_harmonised.parquet`, has one row per
unit and date: `unit_id` (`<scheme>:<version>:<level>:<code>`, ADR 0001),
`level`, `code`, `ref_date`, `year`, `population`, `is_estimate`, `series`.
"""

from pathlib import Path

import pandas as pd

from popmap.adapter import LEVELS, GeographyAdapter
from popmap.crosswalk import codes_in_force

HARMONISED_TABLE = "population_harmonised.parquet"
HARMONISED_COLUMNS = [
    "unit_id",
    "level",
    "code",
    "ref_date",
    "year",
    "population",
    "is_estimate",
    "series",
]


class HarmoniseError(ValueError):
    """Harmonisation would lose, invent or double-count people."""


def to_reference(observations: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Re-express observations on the reference municipalities.

    Returns `ref_code`, `ref_date`, `population`, `is_estimate`, `series`.
    """
    parts = []
    for list_date, group in observations.groupby("list_date"):
        rows = codes_in_force(crosswalk, str(list_date))
        mapped = group.merge(rows, on="source_code", how="left", indicator=True)
        unmapped = mapped.loc[mapped["_merge"] == "left_only", "source_code"]
        if len(unmapped):
            raise HarmoniseError(
                f"Codes with no crosswalk row in force on {list_date}: {sorted(unmapped)[:5]}"
            )
        weights = mapped.groupby(["source_code", "ref_date"])["weight"].sum()
        if not (weights - 1).abs().lt(1e-9).all():
            bad = weights[(weights - 1).abs() >= 1e-9]
            raise HarmoniseError(f"Weights do not sum to 1 on {list_date}: {dict(bad.head(5))}")
        parts.append(mapped)
    mapped = pd.concat(parts, ignore_index=True)
    mapped["population"] = (mapped["population"] * mapped["weight"]).round().astype("int64")

    result = mapped.groupby(["ref_code", "ref_date"], as_index=False).agg(
        population=("population", "sum"),
        is_estimate=("is_estimate", "any"),
        series=("series", "first"),
    )
    series_per_date = mapped.groupby("ref_date")["series"].nunique()
    if (series_per_date > 1).any():
        mixed = list(series_per_date[series_per_date > 1].index)
        raise HarmoniseError(f"More than one series for {mixed}")

    before = observations.groupby("ref_date")["population"].sum()
    after = result.groupby("ref_date")["population"].sum()
    if not before.equals(after):
        changed = (after - before)[after != before]
        raise HarmoniseError(f"Harmonisation changed national totals: {dict(changed)}")
    return result


def aggregate(
    municipal: pd.DataFrame, units: pd.DataFrame, scheme: str, version: str
) -> pd.DataFrame:
    """Sum reference municipalities up to every level of `units` and label each row."""
    parents = units.set_index(["level", "code"])["parent_code"]
    known = set(units.loc[units["level"] == LEVELS[0], "code"])
    missing = sorted(set(municipal["ref_code"]) - known)
    if missing:
        raise HarmoniseError(f"Reference codes that are not units: {missing[:5]}")

    current = municipal.rename(columns={"ref_code": "code"})
    levels = []
    for index, level in enumerate(LEVELS):
        levels.append(current.assign(level=level))
        if index + 1 < len(LEVELS):
            parent = current["code"].map(parents.loc[level])
            if parent.isna().any():
                orphans = sorted(set(current.loc[parent.isna(), "code"]))
                raise HarmoniseError(f"{level} units with no parent: {orphans[:5]}")
            current = (
                current.assign(code=parent)
                .groupby(["code", "ref_date"], as_index=False)
                .agg(
                    population=("population", "sum"),
                    is_estimate=("is_estimate", "any"),
                    series=("series", "first"),
                )
            )
    table = pd.concat(levels, ignore_index=True)
    table["unit_id"] = scheme + ":" + version + ":" + table["level"] + ":" + table["code"]
    table["year"] = table["ref_date"].str[:4].astype("int64")
    return table[HARMONISED_COLUMNS].sort_values(["level", "code", "ref_date"], ignore_index=True)


def harmonise_adapter(adapter: GeographyAdapter) -> pd.DataFrame:
    """Run the core on one adapter's data."""
    municipal = to_reference(adapter.population(), adapter.crosswalk())
    return aggregate(municipal, adapter.units(), adapter.scheme, adapter.reference_version())


def harmonise(adapter: GeographyAdapter, interim_dir: Path) -> pd.DataFrame:
    """Run the step and write its table to `interim_dir`."""
    table = harmonise_adapter(adapter)
    table.to_parquet(interim_dir / HARMONISED_TABLE, index=False)
    return table

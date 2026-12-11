"""Pipeline step 4: put every year's population on the reference geography (SPEC section 7).

The core is source-agnostic: it only sees what a `GeographyAdapter` returns
(SPEC section 4.3), and works the same for every scope (ADR 0020).

1. `to_reference`: each observation is matched to the crosswalk row of its
   code that was in force on its `list_date`, multiplied by the weight and
   summed by reference unit and date. Two properties are checked on
   every run and fail it if broken (SPEC section 9): every observation is
   mapped exactly once with weights summing to 1, and the total of
   every date is the same before and after.
2. `aggregate`: reference units are summed up the hierarchy given by
   `units()`, one level at a time, in the order of the adapter's `levels`
   (for Italy: municipality, province, region, country). A parent gets a
   figure only in the years when all its children have one: Eurostat has a
   few gaps (ADR 0022), and a sum of some children would look like a fall.

The output, `population_harmonised.parquet` in the scope's interim folder,
has one row per unit and date: `unit_id` (`<scheme>:<version>:<level>:<code>`,
ADR 0001), `level`, `code`, `ref_date`, `year`, `population`, `concept`,
`flags`, `series`.
"""

from pathlib import Path

import pandas as pd

from popmap.adapter import GeographyAdapter, join_flags
from popmap.crosswalk import codes_in_force

HARMONISED_TABLE = "population_harmonised.parquet"
HARMONISED_COLUMNS = [
    "unit_id",
    "level",
    "code",
    "ref_date",
    "year",
    "population",
    "concept",
    "flags",
    "series",
]
# How each column is combined when rows are summed into one: people add up,
# flags are merged (a sum that includes an estimate is an estimate), and the
# concept and series must be the same for the whole date (checked separately).
COMBINE = {
    "population": ("population", "sum"),
    "flags": ("flags", join_flags),
    "concept": ("concept", "first"),
    "series": ("series", "first"),
}


class HarmoniseError(ValueError):
    """Harmonisation would lose, invent or double-count people."""


def check_one_per_date(observations: pd.DataFrame, column: str) -> None:
    """Every observation of a date has the same `column` (series or concept).

    Mixing two series or two concepts on one date would sum unlike figures.
    """
    per_date = observations.groupby("ref_date")[column].nunique()
    if (per_date > 1).any():
        mixed = list(per_date[per_date > 1].index)
        raise HarmoniseError(f"More than one {column} for {mixed}")


def to_reference(observations: pd.DataFrame, crosswalk: pd.DataFrame) -> pd.DataFrame:
    """Re-express observations on the reference units.

    Returns `ref_code`, `ref_date`, `population`, `concept`, `flags`, `series`.
    """
    for column in ("series", "concept"):
        check_one_per_date(observations, column)
    all_reference_codes = set(crosswalk["ref_code"])
    parts = []
    empty = []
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
        empty.append(not_yet_created(group, all_reference_codes - set(rows["ref_code"])))
    mapped = pd.concat(parts, ignore_index=True)
    mapped["population"] = (mapped["population"] * mapped["weight"]).round().astype("int64")
    result = mapped.groupby(["ref_code", "ref_date"], as_index=False).agg(**COMBINE)
    result = pd.concat([result, *empty], ignore_index=True).astype({"population": "int64"})

    before = observations.groupby("ref_date")["population"].sum()
    after = result.groupby("ref_date")["population"].sum()
    if not before.equals(after):
        changed = (after - before)[after != before]
        raise HarmoniseError(f"Harmonisation changed totals: {dict(changed)}")
    return result


def not_yet_created(group: pd.DataFrame, codes: set[str]) -> pd.DataFrame:
    """Zero rows, on each date of `group`, for reference units nothing maps onto.

    A reference unit with no crosswalk row in force on a list date did not
    exist yet: its people were counted in the units it was later carved
    from (Misiliscemi, created from Trapani in 2021). Its population on
    that date is zero, not unknown, so the zero is written out. Without it
    `aggregate` would see a province with a child missing and leave the
    province without a figure. A unit that does have a crosswalk row but
    no observation stays missing: that is a real gap in the source.
    """
    columns = ["ref_code", "ref_date", "population", "concept", "flags", "series"]
    if not codes:
        return pd.DataFrame(columns=columns)
    dates = group.groupby("ref_date", as_index=False).agg(
        concept=("concept", "first"), series=("series", "first")
    )
    zeros = dates.merge(pd.DataFrame({"ref_code": sorted(codes)}), how="cross")
    return zeros.assign(population=0, flags="")[columns].astype({"population": "int64"})


def aggregate(
    reference: pd.DataFrame, units: pd.DataFrame, scheme: str, version: str, levels: list[str]
) -> pd.DataFrame:
    """Sum reference units up through `levels` (finest first) and label each row."""
    parents = units.set_index(["level", "code"])["parent_code"]
    known = set(units.loc[units["level"] == levels[0], "code"])
    missing = sorted(set(reference["ref_code"]) - known)
    if missing:
        raise HarmoniseError(f"Reference codes that are not units: {missing[:5]}")

    current = reference.rename(columns={"ref_code": "code"})
    tables = []
    for index, level in enumerate(levels):
        tables.append(current.assign(level=level))
        if index + 1 == len(levels):
            break
        level_units = units[units["level"] == level]
        next_codes = set(units.loc[units["level"] == levels[index + 1], "code"])
        orphan = ~level_units["parent_code"].isin(next_codes)
        if orphan.any():
            orphans = sorted(level_units.loc[orphan, "code"])
            raise HarmoniseError(
                f"{level} units with no parent among the {levels[index + 1]} units: {orphans[:5]}"
            )
        children_expected = level_units.groupby("parent_code").size()
        parent = current["code"].map(parents.loc[level])
        grouped = current.assign(code=parent).groupby(["code", "ref_date"], as_index=False)
        summed = grouped.agg(**COMBINE, children=("population", "size"))
        complete = summed["children"] == summed["code"].map(children_expected)
        current = summed[complete].drop(columns="children")
    table = pd.concat(tables, ignore_index=True)
    table["unit_id"] = scheme + ":" + version + ":" + table["level"] + ":" + table["code"]
    table["year"] = table["ref_date"].str[:4].astype("int64")
    return table[HARMONISED_COLUMNS].sort_values(["level", "code", "ref_date"], ignore_index=True)


def harmonise_adapter(adapter: GeographyAdapter) -> pd.DataFrame:
    """Run the core on one adapter's data."""
    reference = to_reference(adapter.population(), adapter.crosswalk())
    return aggregate(
        reference, adapter.units(), adapter.scheme, adapter.reference_version(), adapter.levels
    )


def harmonise(adapter: GeographyAdapter, interim_dir: Path) -> pd.DataFrame:
    """Run the step and write its table to `interim_dir`.

    For an adapter that reports census and registry corrections (ISTAT,
    ADR 0036), they are harmonised too and written beside the table, and
    figures that follow large corrections are flagged as breaks.
    """
    # Imported here: corrections.py builds on this module's functions.
    from popmap.corrections import (
        CORRECTIONS_TABLE,
        harmonise_corrections,
        mark_correction_breaks,
    )

    table = harmonise_adapter(adapter)
    corrections = harmonise_corrections(adapter)
    if corrections is not None:
        table = mark_correction_breaks(table, corrections)
    interim_dir.mkdir(parents=True, exist_ok=True)
    table.to_parquet(interim_dir / HARMONISED_TABLE, index=False)
    if corrections is not None:
        corrections.to_parquet(interim_dir / CORRECTIONS_TABLE, index=False)
    return table

"""Census and registry corrections on the reference geography, and the breaks they make (ADR 0036).

From 2019 ISTAT's population on 1 January is the previous year's figure
plus births, deaths and moves, plus an "Aggiustamento statistico": the
people added or removed when that year's permanent census count and the
registry clean-ups are applied. Earlier years were never revised for it, so
a period that spans one carries a correction as well as demographic change
(Prato: +3.2% in 2020, then -2.7% in 2021).

This module does two things with an adapter that reports corrections
(`adapter.CorrectionsSource`):

1. `harmonise_corrections` puts them on the reference geography with the
   same core as the populations (`harmonise.to_reference` and `aggregate`),
   so they add up through provinces and regions exactly as people do.
2. `mark_correction_breaks` flags a unit's figure as a `break` when the
   corrections made in the period that ends on it come to at least
   `BREAK_SHARE` of the unit's population at the start of that period: the
   same mark Eurostat's `b` gets, so the map treats both alike (ADR 0035).

The front end can then show change without the corrections (ADR 0036), from
the cumulative corrections that `export` writes for every unit.
"""

import pandas as pd

from popmap.adapter import CorrectionsSource, GeographyAdapter, join_flags
from popmap.harmonise import aggregate, to_reference

CORRECTIONS_TABLE = "corrections_harmonised.parquet"
# A correction of 1% of a unit's population in one year is a break (ADR 0035).
# On the balances of 2019-2024 this marks 14 province-years, 13 of them in 2020.
BREAK_SHARE = 0.01


def harmonise_corrections(adapter: GeographyAdapter) -> pd.DataFrame | None:
    """The adapter's corrections on its reference units, every level, or None if it has none."""
    if not isinstance(adapter, CorrectionsSource):
        return None
    reference = to_reference(adapter.corrections(), adapter.crosswalk())
    return aggregate(
        reference, adapter.units(), adapter.scheme, adapter.reference_version(), adapter.levels
    )


def mark_correction_breaks(
    table: pd.DataFrame, corrections: pd.DataFrame, share: float = BREAK_SHARE
) -> pd.DataFrame:
    """Add `break` to the flags of every figure that ends a period with large corrections.

    `table` and `corrections` are harmonised tables (`harmonise.HARMONISED_COLUMNS`).
    A correction dated on observation i is compared with the unit's
    population at observation i-1, the start of the period it was made in.
    """
    result = table.copy()
    dates = sorted(result["ref_date"].unique())
    previous = {date: dates[i - 1] for i, date in enumerate(dates) if i > 0}
    size = result.set_index(["unit_id", "ref_date"])["population"]
    rows = corrections[corrections["ref_date"].isin(previous)]
    start = pd.Series(
        [
            size.get((u, previous[d]))
            for u, d in zip(rows["unit_id"], rows["ref_date"], strict=True)
        ],
        index=rows.index,
        dtype="float64",
    )
    large = rows[(rows["population"].abs() >= share * start) & start.gt(0)]
    marked = set(zip(large["unit_id"], large["ref_date"], strict=True))
    hit = [(u, d) in marked for u, d in zip(result["unit_id"], result["ref_date"], strict=True)]
    result.loc[hit, "flags"] = [join_flags([f, "break"]) for f in result.loc[hit, "flags"]]
    return result

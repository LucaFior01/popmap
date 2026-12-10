"""World scope, validation: the checks of SPEC section 9 that apply to countries (ADR 0021).

- `hierarchy`: every year, the countries add up to the world unit.
- `complete`: every country has a figure on every date (WPP has no gaps).
- `wpp_world_total`: the sum of the countries on the map, plus the areas
  without a shape (Gibraltar, Tokelau, listed in the manifest as not
  shown), equals WPP's own World total within 0.001%. The difference left is
  rounding: WPP gives each figure to the person, but rounds them separately.
"""

from pathlib import Path
from typing import Any

import pandas as pd

from popmap.harmonise import HARMONISED_TABLE
from popmap.scope_checks import compare_totals, levels_add_up, write_report
from popmap.validate import CheckResult
from popmap.world import fetch
from popmap.world.adapter import WorldAdapter
from popmap.world.natural_earth import MapUnitRule

WORLD_TOLERANCE = 0.00001  # 0.001%


def check_complete(table: pd.DataFrame, level: str) -> CheckResult:
    """Every unit of `level` has a figure on every date of the table."""
    rows = table[table["level"] == level]
    per_unit = rows.groupby("code")["ref_date"].nunique()
    dates = table["ref_date"].nunique()
    gaps = per_unit[per_unit < dates]
    return CheckResult(
        "complete",
        gaps.empty,
        f"{len(gaps)} of {len(per_unit)} units miss a date, over {dates} dates",
        [{"code": code, "dates": int(n)} for code, n in gaps.items()],
    )


def validate_world(interim_dir: Path, rules: list[MapUnitRule] | None = None) -> dict[str, Any]:
    """Run the checks, write the report, and raise `ValidationError` if any failed."""
    adapter = WorldAdapter(interim_dir, rules)
    table = pd.read_parquet(interim_dir / HARMONISED_TABLE)
    world = table[table["level"] == "world"].set_index("year")["population"]
    not_shown = {r.code for r in adapter.rules if r.kind == "population_not_shown"}
    countries = pd.read_parquet(interim_dir / fetch.COUNTRIES_TABLE)
    hidden = countries[countries["iso3"].isin(not_shown)].groupby("year")["population"].sum()
    world = world + hidden.reindex(world.index, fill_value=0)
    wpp_world = pd.read_parquet(interim_dir / fetch.WORLD_TABLE).set_index("year")["population"]
    checks = [
        levels_add_up(table, adapter.units(), adapter.levels),
        check_complete(table, "country"),
        compare_totals("wpp_world_total", world, wpp_world, WORLD_TOLERANCE, "years"),
    ]
    return write_report(
        interim_dir, checks, {"reference_version": adapter.reference_version()}, [], []
    )

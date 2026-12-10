"""Europe scope, validation (ADR 0022).

- `hierarchy`: every year, NUTS 3 regions add up to their NUTS 2 region,
  NUTS 2 regions to their country, and countries to Europe, wherever the
  parent has a figure (a parent with a missing child has none, by design).
- `every_region_has_data`: every NUTS 3 region of a country shown has at
  least one figure. A region with none means Eurostat and GISCO use
  different NUTS versions; the run fails rather than draw it grey for ever.
- `eurostat_nuts2`, `eurostat_countries`: the sums equal Eurostat's own
  published NUTS 2 and country figures within 0.1% (the tolerance of ADR 0003).
"""

from pathlib import Path
from typing import Any

import pandas as pd

from popmap.europe.adapter import EuropeAdapter
from popmap.harmonise import HARMONISED_TABLE
from popmap.scope_checks import compare_totals, levels_add_up, write_report
from popmap.validate import CheckResult

EUROSTAT_TOLERANCE = 0.001  # 0.1%, as ADR 0003


def check_every_region_has_data(table: pd.DataFrame, units: pd.DataFrame) -> CheckResult:
    """Every NUTS 3 unit has at least one figure."""
    expected = set(units.loc[units["level"] == "nuts3", "code"])
    present = set(table.loc[table["level"] == "nuts3", "code"])
    missing = sorted(expected - present)
    return CheckResult(
        "every_region_has_data",
        not missing,
        f"{len(missing)} of {len(expected)} NUTS 3 regions have no figure in any year",
        [{"code": code} for code in missing],
    )


def validate_europe(interim_dir: Path) -> dict[str, Any]:
    """Run the checks, write the report, and raise `ValidationError` if any failed."""
    adapter = EuropeAdapter(interim_dir)
    table = pd.read_parquet(interim_dir / HARMONISED_TABLE)
    units = adapter.units()
    published = adapter.eurostat().set_index(["geo", "year"])["population"]
    published.index.names = ["code", "year"]

    def ours(level: str) -> pd.Series:
        return table[table["level"] == level].set_index(["code", "year"])["population"]

    checks = [
        levels_add_up(table, units, adapter.levels),
        check_every_region_has_data(table, units),
        compare_totals(
            "eurostat_nuts2", ours("nuts2"), published, EUROSTAT_TOLERANCE, "region-years"
        ),
        compare_totals(
            "eurostat_countries", ours("country"), published, EUROSTAT_TOLERANCE, "country-years"
        ),
    ]
    return write_report(
        interim_dir,
        checks,
        {
            "reference_version": adapter.reference_version(),
            "eurostat_updated": adapter.eurostat_updated(),
        },
        [],
        [],
    )

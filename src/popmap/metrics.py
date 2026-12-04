"""The map's metrics, in Python, for testing (SPEC section 6).

The front end computes the same metrics in TypeScript (`site/src/metrics.ts`)
from the exported population table. Both are tested against the same cases
in `tests/fixtures/metrics_cases.json`, so the two cannot drift apart.

For a base year b and a comparison year t, with populations P_b and P_t:

- index = P_t / P_b x 100
- percent change = index - 100
- absolute change = P_t - P_b
- annualised growth rate = (P_t / P_b)^(1 / (t - b)) - 1, undefined when t = b
- relative index = unit index / national index x 100

t may be earlier than b; every formula stays defined (the annualised rate
then has a negative exponent, which still compounds back to the index).
"""

import math


def index(p_base: float, p_comparison: float) -> float:
    """Population at t as a percentage of population at b; 100 means no change."""
    return p_comparison / p_base * 100


def percent_change(p_base: float, p_comparison: float) -> float:
    """Change from b to t in percent."""
    return index(p_base, p_comparison) - 100


def absolute_change(p_base: float, p_comparison: float) -> float:
    """Change from b to t in people."""
    return p_comparison - p_base


def annualised_rate(p_base: float, p_comparison: float, base: int, comparison: int) -> float:
    """Yearly growth rate (0.01 = 1% a year) that compounds from P_b to P_t; NaN when t = b."""
    if comparison == base:
        return math.nan
    return float((p_comparison / p_base) ** (1 / (comparison - base)) - 1)


def relative_index(unit_index: float, national_index: float) -> float:
    """The unit's index relative to Italy's: above 100 means it grew faster than the country."""
    return unit_index / national_index * 100


def spans_break(base: int, comparison: int, breaks: list[tuple[int, int]]) -> bool:
    """True if the years between b and t (either order) cross a series break.

    A break `(before, after)` lies between 1 January of `before` and of `after`.
    """
    low, high = min(base, comparison), max(base, comparison)
    return any(low <= before and after <= high for before, after in breaks)

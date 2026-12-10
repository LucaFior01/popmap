# 0025. Colour domain: let a few outliers take the end colour

Status: Proposed (10 December 2026). Amends ADR 0013 for the case below.

## Context

ADR 0013 sets the colour domain, for a base year, to the largest deviation from "no change" over every unit and comparison year, so the colours stay put while the comparison year moves. That works for Italy, where provinces' changes are of the same order. On the World map from 1950 it does not: Qatar and the United Arab Emirates grew more than 100-fold, so the domain reaches about ±15,800% and every other country, from +50% to +600%, gets nearly the same pale colour.

## Options considered

1. **Keep the largest deviation.** The world map is close to blank.
2. **A logarithmic scale for the index.** Treats a halving and a doubling alike, which suits long periods, but changes how every map reads and the legend for every measure.
3. **Ignore the most extreme values when they dominate.** If the largest deviation is more than 3 times the 98th percentile of all deviations, use the 98th percentile; values beyond it take the colour at the end of the scale, and the legend writes that end as "≥" or "≤".

## Choice

Option 3. The threshold (3 times the 98th percentile) is a constant in `site/src/colour.ts`. The domain is still fixed for a base year and still symmetric about "no change".

## Consequences

- On the World map from 1950 the domain is about ±1,050%, and the Gulf states, Djibouti and a few others share the darkest purple; their exact figures are in the tooltip and the CSV.
- The rule also applies wherever a few units dominate, which was measured on the real data for every base year (largest deviation divided by the 98th percentile, worst base year):

  | Map | Index or % change | Absolute change |
  |---|---|---|
  | World, countries | 15.1 (1950) | 13.4 (1975) |
  | Europe, countries | 1.9 | 4.2 (2022) |
  | Europe, NUTS 2 | 3.0 (2016) | 6.6 (2022) |
  | Europe, NUTS 3 | 5.6 (2021) | 23.3 (2022) |
  | Italy, regions | 1.3 | 2.1 |
  | Italy, provinces | 1.5 | 7.5 (2018) |

  So Italy's region maps look as before, and so do its province maps for the index and % change. For absolute change by province, Rome and Milan (whose gains or losses are several times anyone else's) now take the end colour, and the other provinces get more contrast than under ADR 0013.

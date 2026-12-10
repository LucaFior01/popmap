# 0020. Scopes: World, Europe and Italy as separate maps

Status: Proposed (10 December 2026). The owner chose "countries worldwide plus Europe by region" on 10 December 2026; the details below wait for review in the pull request.

## Context

The owner asked to extend the map from Italy to the whole world. SPEC section 10.2 planned only the EU, through Eurostat and NUTS. Searching for sources on 10 December 2026 found no official, annual, worldwide series of population by subnational region:

- The UN's World Population Prospects (WPP 2024) covers every country, every year since 1950, but only at country level (ADR 0021).
- Eurostat publishes population by NUTS 2 and NUTS 3 region for EU, EFTA and candidate countries, complete from 2014 (ADR 0022).
- Worldwide regional figures exist only as models: the JRC's gridded GHS-POP (every five years from 1975) summed over admin-1 shapes, or the World Bank's discontinued 2000–2014 database for 75 countries.

The sources differ in unit lists, reference dates, years and licences, so they cannot be mixed in one map without hiding those differences.

## Options considered

1. **One world map** that shows Italian provinces, European NUTS regions and other countries side by side. Colours would compare a province with a country, units would have different reference dates, and the year range would be the intersection of all sources (2014 onward).
2. **Separate scopes, picked by the user.** Each scope is a self-contained map with its own source, units, years and files: World (countries, UN), Europe (NUTS, Eurostat), Italy (ISTAT, as now).
3. **Countries everywhere plus modelled regions outside Europe** (GHS-POP). The owner declined this for now: the figures are modelled and five-yearly.

## Choice

Option 2.

- A scope is named `world`, `europe` or `italy`. Its files live in `site/data/<scope>/`: `population.json`, one `<level>.topo.json` per map level, `manifest.json`.
- Each scope has its own adapter behind the `GeographyAdapter` Protocol and its own levels: `world` has `country`; `europe` has `country`, `nuts2` and `nuts3`; `italy` keeps `region` and `province`.
- The front end gains a Scope control. The Level control lists only the chosen scope's levels, and the year sliders take the chosen scope's years. The URL gets `scope=`; a link without it opens Italy, so links shared before this change still work.
- "Relative to Italy" becomes "relative to the total of the units on the map" (ADR 0024).
- Italy also appears inside the Europe scope, in NUTS regions from Eurostat. The Italy scope stays on ISTAT, which is more detailed and starts earlier.
- `popmap build` gets `--scope` (default: all three).

## Consequences

- SPEC section 4.3 says a new source must not change the front end. The scope control is a one-off exception: after it, adding a fourth scope (for example the modelled regions of option 3) is an adapter, a scope name and two interface strings.
- Each scope loads only when picked, so the first load stays under the 1 MB budget (SPEC section 8.7).
- SPEC goes to version 1.3, with a section on scopes.

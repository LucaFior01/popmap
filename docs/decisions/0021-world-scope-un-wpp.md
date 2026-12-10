# 0021. World scope: UN World Population Prospects and Natural Earth shapes

Status: Proposed (10 December 2026).

## Context

The World scope (ADR 0020) needs a population figure for every country and year, and a shape for every country. Facts checked on 10 December 2026:

- **WPP 2024** is the latest edition of the UN's World Population Prospects. The next one is postponed to 11 July 2027. Its download page is built from `https://population.un.org/wpp/assets/downloads.json`, which lists every file with its path.
- `WPP2024_Demographic_Indicators_Medium.csv.gz` (16.6 MB) has one row per location and year, 1950 to 2101, with `TPopulation1Jan` (population on **1 January**, in thousands, three decimals, so exact to the person) and `TPopulation1July`. 237 rows per year are countries or areas (`LocTypeName` = `Country/Area`), each with an ISO 3166 alpha-3 code. Estimates run to 2023; later years are the medium projection.
- On 19 January 2026 the UN published an interim update, `WPP2024_CSV_files_update.zip`, which replaces Togo's series only (a double correction for census undercount).
- WPP reports every year on today's borders: Germany before 1990 is both German states, the Soviet successor states are separate from 1950.
- Licence: CC BY 3.0 IGO.
- **Natural Earth** admin-0 countries at 1:50 million (`ne_50m_admin_0_countries.zip`, 0.8 MB, public domain) has 242 shapes. Joined on `ISO_A3_EH` it matches all but 9 WPP countries and 9 shapes.

The World Bank's population series (from 1960) is derived from WPP, so it adds nothing.

## Options considered

1. **1 July (`TPopulation1July`)**, the figure most quoted from WPP.
2. **1 January (`TPopulation1Jan`)**, the same reference date as ISTAT and Eurostat.

For shapes: Natural Earth (public domain, ISO codes) or geoBoundaries (CC BY 4.0, heavier, its codes need the same matching). GADM is non-commercial only.

## Choice

Population on 1 January (option 2), so every scope has the same date convention. Natural Earth 1:50m shapes.

- Years: 1 January 1950 to 1 January of the year the pipeline runs. Years after 2024 are the medium projection and carry the flag `projection`; 1 January 2024 is between the last estimate (mid-2023) and the first projection and is flagged too.
- The Togo rows of the interim update replace those of the main file.
- The map's units are WPP's countries, identified by ISO alpha-3 code. A small table, `src/popmap/world/map_units.csv`, says what to do where WPP and Natural Earth disagree, each with a reason:
  - WPP figures added into the country whose Natural Earth shape includes them: Réunion, Mayotte, Guadeloupe, Martinique and French Guiana into France; Bonaire, Sint Eustatius and Saba into the Netherlands.
  - Natural Earth shapes merged into the country WPP counts them in: Somaliland into Somalia, Northern Cyprus into Cyprus, Åland into Finland, Norfolk Island into Australia. Kosovo's shape (code `-99` in Natural Earth) is matched to WPP's `XKX`.
  - Shapes with no WPP population, left off the map: Antarctica, French Southern and Antarctic Lands, Heard and McDonald Islands, South Georgia, British Indian Ocean Territory, Pitcairn, Siachen Glacier.
  - WPP areas with no shape at 1:50m, listed in the manifest as not shown: Gibraltar and Tokelau.
- Areas and centroids are computed in the Equal Earth projection (EPSG:8857), which is equal-area (ADR 0023).

## Consequences

- The units are the UN's areas, which are not all sovereign states (for example Hong Kong, Puerto Rico, Western Sahara). Names come from Natural Earth's `NAME_EN` field; the about panel says the boundaries do not imply any opinion on the status of a territory.
- Each new WPP edition (July 2027) is a new release file for the monthly run.
- Validation: the sum of the map's countries, plus the areas not shown (Gibraltar and Tokelau), equals WPP's own World total within 0.001%. WPP's World total is not revised by the interim update, so the check first moves it by the updated countries' change.

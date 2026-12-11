# 0016. Yearly figures 1982–2001 from ISTAT's intercensal reconstructions

Status: Accepted (11 December 2026). Mad asked for it on 11 December 2026, so that periods in the 1980s and 1990s have more than two or three points, and approved the merge the same day.

## Context

ADR 0014 brought the censuses of 1951–2001 onto the map: one figure every ten years, then yearly from 2002. It noted that ISTAT also publishes yearly reconstructions for 1982–1991 and 1992–2001 for every municipality, on the municipality lists of their time, and left them for later. Before 1982 the yearly reconstructions exist only for the provinces of the time, so 1952–1981 stays at census years.

Checked against the live sources on 11 December 2026:

| Source | What it has | List of municipalities |
|---|---|---|
| demo.istat.it, `tavole/?t=ricostruzione82`: `RICOSTRUZIONE_1982_1991_TUTTO.zip` (27 MB) | 1 January 1982–1991, by municipality, sex and age | 8,086: the 1981 census list, codes of the 95 provinces of the time |
| SDMX `164_279_DF_DCIS_RICPOPRES1991_23` | the same figures | codes from different dates mixed (the 103-province codes of 1995, with municipalities merged in 1995–1998 still apart) |
| SDMX `164_305_DF_DCIS_RICPOPRES2001_23` (10 MB, 26 seconds) | 1 January 1992–2001, by municipality, plus a "1991" | 8,100: the 2001 census list, 103 provinces, without Fonte Nuova |
| demo.istat.it, `app/?i=R92` | the 1992–2001 figures through a query form | the form answers "Errore non specificato" to every query |

Findings:

- **Both are 1 January figures** (`DATA_TYPE` `JAN`, "population on 1st January"; the demo file's page says "al 1° gennaio").
- **The 1992–2001 dataflow's "1991" is the census count of 20 October 1991**, not 1 January: on today's provinces it equals ISTAT's census series exactly, in every province.
- **The 1982–1991 file is on one dated list.** Its 8,086 municipalities are the 8,100 in force on the 1991 census day minus 14 created during the decade (San Cesareo, Massa di Somma, Bellizzi, Torrenova, Ragalna, Santa Maria Coghinas, Erula, Stintino, Cardedu, Lodine, Quartucciu, Castiadas, Piscinas, Elmas), whose people it counts in the municipalities they came from. SITUAS's events start in December 1991, so the crosswalk sees all 8,100 as in force on 20 October 1991 and maps them like any other code. The SDMX copy of the same numbers mixes codes from different dates and could not be mapped as one list.
- **The 1992–2001 dataflow is on the list in force on 14 October 2001**, the day before Fonte Nuova was created, exactly. ISTAT's note says why: Fonte Nuova was created a week before the 2001 census and could not be reconstructed. Municipalities split off during the decade (Fiumicino, Statte, Cavallino-Treporti, Padru, Monserrato) have 0 until their first year; merged ones are given as the merger throughout.
- **Both add up exactly to ISTAT's figure for Italy** in every year, in the same file or response.
- **Joins, on today's 110 provinces** (largest gap between a census count and 1 January of the next year):

| Census | 1 January after | Italy | Largest province gap |
|---|---|---|---|
| 1981 (25 October) | 1982, from the 1982–1991 file | −0.06% | Lodi −2.27%, Verbano-Cusio-Ossola −1.19%, Medio Campidano −1.06% |
| 1991 (20 October) | 1992, from the 1992–2001 dataflow | −0.01% | Mantova 0.76% |
| 2001 (21 October) | 2002, from the 2002–2019 reconstruction | 0.00% | Prato 0.35% |

- **The 1982–1991 reconstruction does not quite meet the 1991 census.** On 1 January 1991 Lodi is 3.1% below the census of October 1991, Crotone 1.8% above, Verbano-Cusio-Ossola 1.1% below; in small municipalities the gap is much larger (Maccastorna: 24 people against the census's 79). The 1992–2001 one meets both of its censuses. So the change from 1991 to 1992 jumps in a few provinces: Lodi +3.4% (its usual yearly change is about +0.5%), Crotone −1.9%. The standard deviation of provincial yearly change is 0.51% that year, against 0.32–0.48% in every other year from 1983 to 2003. From 2001 to 2002 there is no such jump (0.45%).
- **Partial transfers between provinces from 1991 to 2001** (ignored, as in ADR 0005): Lacchiarella and Siziano (Milano, Pavia) swapped land in 1998, and Rocca Pietore (Belluno) ceded land to Canazei (Trento) in 1998. Neither shows in the joins above.

## Options considered

Source of 1982–1991:

1. **SDMX for both periods**, one reader. Its 1982–1991 list mixes dates, so the crosswalk cannot place it without hand-made exceptions.
2. **The demo.istat.it file for 1982–1991, SDMX for 1992–2001.** Two readers, but each table is on one dated list that the crosswalk already knows.

Which figure stands for 1991 and 2001 on the map, where both a census count and 1 January exist with the same year label (labels must be unique, ADR 0024):

1. **Keep the census counts, drop 1 January 1991 and 2001.** The steps around them become uneven (1 January 1990, 20 October 1991, 1 January 1992).
2. **Keep 1 January, keep the census counts out of the map.** Every step from 1982 is one year. The census counts of 1991 and 2001 still check the joins.

How to handle the 1991/1992 jump:

1. **Show ISTAT's figures as published, and declare a break** between 1991 and 1992.
2. **Rescale the 1982–1991 figures** so they meet the 1991 census. That would be our own estimate presented as ISTAT's, the kind of adjustment the comparability audit advised against.
3. **Leave 1982–1991 out** and add only 1992–2001.

## Choice

Source option 2, labels option 2, jump option 1.

- `istat/intercensal.py` reads both and `popmap fetch-intercensal` keeps them in `data/intercensal/`, one CSV per period (one row per municipality, one column per year, about 450 KB each) and a JSON file with the downloads, as for the censuses (ADR 0014). The build reads only the CSVs.
- The 14 municipalities missing from 1982–1991 get 0 (`NOT_RECONSTRUCTED`), like Mappano before 2017, so their provinces still have totals.
- The adapter checks that each table's municipalities are exactly those in force on its list date (20 October 1991, 14 October 2001), and fails otherwise.
- The map shows the censuses of 1951–1981 on census day, then 1 January every year from 1982.
- Breaks: **1981/1982** (census counts to 1 January estimates; replaces the 2001/2002 break of ADR 0015) and **1991/1992** (a change of reconstruction, with the provinces that jump named). None between 2001 and 2002, where the join is smooth.
- The validation check `census_join` compares each census of 1981, 1991 and 2001 with 1 January of the next year, per province: within 1%, or 3% after 1981, because ISTAT's 1982–1991 reconstruction starts 2.27% from the census in Lodi. A table on the wrong municipalities would show as a bigger gap.

## Consequences

- Periods from 1982 have yearly steps, so Play no longer jumps ten years at a time after 1981.
- The figures for 1982–1991 in small municipalities are poor (see Maccastorna). The map shows provinces, where the gap is at most 3%, but a municipality map (SPEC section 10.3) should not use 1982–1991 without a closer look.
- The census counts of 1991 and 2001 are still in `data/census/`, used only by validation.
- Refreshing either table is a deliberate `popmap fetch-intercensal` and a commit. ISTAT's SDMX service cut every request off after 13 seconds for about half an hour on 11 December 2026 after a burst of exploratory queries; one request at a time works.

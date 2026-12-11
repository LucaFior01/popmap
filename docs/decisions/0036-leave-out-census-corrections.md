# 0036. Italy: an option to leave ISTAT's census and registry corrections out of the change

Status: Accepted (11 December 2026). Accepted with the option named after ISTAT's own term, "statistical adjustments". The owner chose this (option B of the data-comparability review) on 11 December 2026.

## Context

From 2019 ISTAT's population on 1 January of year Y+1 is the population on 1 January Y, plus births, minus deaths, plus moves between municipalities and from abroad, plus an "Aggiustamento statistico": the people added or removed when the year's permanent census count and the registry clean-ups (registrations and cancellations "per altri motivi") are applied. Earlier figures are never revised for it. So the change of a period after 2019 mixes demography with revisions of the count, and the revisions are uneven: in 2020 Campania lost 56,342 people (1.0%) to them while Toscana gained 22,032 ([ISTAT, Censimento e dinamica demografica 2020](https://www.istat.it/it/files/2021/12/CENSIMENTO-E-DINAMICA-DEMOGRAFICA-2020.pdf)); in 2021 the signs by area flipped. Before 2019 the intercensal reconstruction spread the 2011 census correction smoothly over the years, so the problem is new with the permanent census.

**Source.** demo.istat.it publishes the demographic balance of every year from 2019 by municipality, one file per year: `P2_<YYYY>_it_Comuni.zip`, linked from `https://demo.istat.it/app/?i=P02` (checked 11 December 2026). The total block of each file has the population on 1 January, births, deaths, the three migration balances, territorial changes, "Aggiustamento statistico", the total balance and the population on 31 December. On the files of 2019–2024:

| Balance year | Corrections, Italy | Start = POSAS of 1 January | End = POSAS of the next 1 January |
|---|---|---|---|
| 2019 | −114,125 | 59,816,673 | 59,641,488 |
| 2020 | −157,492 | 59,641,488 | 59,236,213 |
| 2021 | −65,037 | 59,236,213 | 59,030,133 |
| 2022 | +28,016 | 59,030,133 | 58,997,201 |
| 2023 | −16,016 | 58,997,201 | 58,971,230 |
| 2024 | −7,281 | 58,971,230 | 58,943,464 |

The file's "Aggiustamento statistico" is larger than the figure in ISTAT's census press release (−42,768 for 2020), because the file also counts the registry clean-ups that the press release puts among moves. Both are revisions of the count rather than people being born, dying or moving, so the map takes out the whole column and calls it by ISTAT's own name, "statistical adjustments" ("aggiustamenti statistici"), so the label says exactly what is left out. Per municipality the file has only the combined column; the census part alone is published only for Italy and the regions. Not every registry clean-up is a pure error of the count: many cancellations remove people who left, often abroad, years earlier without telling the registry. That emigration really happened, but in no single year the map can attribute it to, so it is left out with the rest and the note says so. The file of the latest year (2025) is provisional: it has no adjustment yet, and its 31 December is computed from flows, which is also what ISTAT's estimate for 1 January 2026 is. Its correction is 0.

## Options considered

1. **Nothing beyond the break dots (ADR 0035).** The reader is warned but cannot see the demographic change.
2. **An option to leave the corrections out**, for Italy only: the change of a period counts births, deaths and moves.
3. **Rebuild a smooth series**, spreading each year's correction back over earlier years, as ISTAT did for 2002–2019. That invents figures ISTAT has not published, and changes with every new census round.

How to take the corrections out of a period's change, base year b and comparison year t:

- **From the later date's population.** For b < t: P_t − C(b, t), where C is the corrections made between the two dates; for t < b, P_b − C(t, b). The change is then (P_b + births − deaths + moves) against P_b, and going there and back still gives index × index = 100².
- **From a chained series** anchored on 2019. The base year's figure would then not be ISTAT's published one.

## Choice

Option 2, taking the corrections off the later date.

- `fetch_population` downloads every balance year from the P02 page (link discovery as for POSAS, ADR 0002) and `istat/balance.py` reads it, checking every row: the parts add up to the total balance and start plus total equals end. A file whose layout differs fails the run.
- `IstatAdapter.corrections()` gives each year's corrections dated on the next 1 January, on the municipality list at the end of the year. They go through the same harmonisation core as the populations, so they add up through provinces and regions the same way, and are written to `corrections_harmonised.parquet`.
- A validation check, `balance_join`, requires every province's balance to end exactly on its population of the next 1 January. If it did not, the corrections would be attached to the wrong period.
- `population.json` gains an optional per-unit array, `corrections`: the corrections made since the first observation, at each observation. A period's corrections are one subtraction. Units with no corrections have no array.
- The settings panel gets "Italy: leave out statistical adjustments" (URL `corr=1`). With it on, Italy's units use P_t − C on the map, in the colour scale and in the card; the card shows the corrections in the period as a row whenever there are any; the notes say the option is on and that other places are as published. The CSV always gives the published figures plus a `statistical_adjustments` column.

## Consequences

- The option affects only Italy, and only periods that include years from 2019: before 2019 the corrections are inside ISTAT's reconstruction and cannot be separated. The note says so.
- Eurostat's and the UN's figures stay as published: Eurostat publishes no correction series, and the UN's are a smooth model.
- Seven more downloads per run (about 0.6 MB each). Each is a release file in the monthly check, so a revised balance triggers a rebuild.
- When ISTAT publishes the final 2025 balance, its corrections appear and change the 2026 figure's period; the monthly run picks that up as a revised file.

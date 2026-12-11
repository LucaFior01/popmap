# 0035. Mark series breaks on the map with dots, and treat ISTAT's large census corrections as breaks

Status: Accepted (11 December 2026). Accepted with the dots on the choropleth only; the cartogram shows breaks in the card and the notes. The owner asked for breaks to be visible on the map itself after the data-comparability review of 11 December 2026.

## Context

Until now a series break was only a sentence: in the notes for a break that affects a whole source (Italy 2001/2002 and 2018/2019) and in the hover card for one unit's own break (Eurostat's `b` flag, ADR 0022). The colour of a broken unit looked as reliable as any other. On the Europe layer the breaks are large and are never carried back by Eurostat:

| Country | Year of the break | Change in that year |
|---|---|---|
| North Macedonia | 2022 (2021 census) | −11.2% |
| Poland | 2021 (2021 census) | −2.3% |
| Czechia | 2021 (2021 census) | −1.9% |
| Serbia | 2023 (2022 census) | −2.3% |
| Germany | 2023 (2022 Zensus) | −0.1%, about −1.4 million hidden under the arrival of Ukrainian refugees |

So most of North Macedonia's decline over 2014–2025 is the census, not emigration in those years.

Italy's provinces have the same problem without a flag. From 2019 each year includes that year's census and registry corrections (ADR 0036). In ISTAT's balances for 2019–2024 on the 2026 provinces, a correction of 1% of the population or more occurred 14 times: 13 provinces in 2020 (Prato +3.2%, then −3.0% in 2021; Crotone, Isernia, Cosenza, Campobasso, Benevento and others about −2%) and Prato again in 2021. Three regions reach 1% on their own total in 2020: Molise, Campania and Calabria. On the provinces of the time, a correction of 0.5% or more occurred about 60 times.

## Options considered

How to show a break:

1. **Card only**, as now. Invisible until you hover.
2. **Hatch the unit like "no data".** Hides the colour, although the figure exists.
3. **Dots over the colour.** The colour still reads; the dots say part of the change may be a revision of the count. They are lighter than the no-data hatch, so the two are not confused.
4. **A thicker outline.** Clashes with the hover outline and disappears at small sizes.

Which ISTAT corrections count as a break:

- **Every correction.** Every Italian unit would be dotted for any period after 2019.
- **A threshold.** A correction of at least **1%** of the unit's population at the start of the year. That is the size of the smaller Eurostat breaks above, and twice the largest year-to-year move of a typical province (median absolute change about 0.3% a year).

## Choice

Option 3 with a 1% threshold.

- `corrections.mark_correction_breaks` adds the flag `break` to a unit's figure on 1 January Y+1 when the corrections of year Y come to 1% or more of its population on 1 January Y. It runs for every level, so a region is flagged on its own total, not because one of its provinces is.
- A unit whose own series has a break within the period (`b` from Eurostat or a flagged correction from ISTAT) is drawn with small dots over its colour on the choropleth. The legend gets a "series break" swatch and the notes a line, only when a dotted unit is on screen. The population cartogram has no dots: its shapes are often a few pixels across, and a pattern on them reads as noise (the owner disliked dotted marks there). On the cartogram a note says some areas have a break and their card gives the years, and the legend has no swatch.
- The card's warning names the source: Eurostat's break, or ISTAT's corrections with the year.
- Breaks that affect every unit of a source (Italy 2001/2002, 2018/2019) stay a note, not dots: dotting all of Italy would say nothing about which places are affected.
- When the corrections are left out of the change (ADR 0036), Italy's dots disappear, because the change they warn about is no longer in the figure.

## Consequences

- The threshold is a constant, `BREAK_SHARE`, in `corrections.py`. Changing it changes which provinces are dotted; it is recorded here so it is not changed silently.
- A new colour, `--map-break`, joins the theme's map colours (ADR 0031).
- The world layer has no unit breaks: WPP is a smooth model by construction.

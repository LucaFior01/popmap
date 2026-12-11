# 0034. Say what each source counts: the UN's figures are not resident population, and the 2019 note

Status: Proposed (11 December 2026). The owner asked for these fixes after the data-comparability review of 11 December 2026.

## Context

A review of how comparable the figures are over time and between sources (thread "Check data is comparable across time", 11 December 2026) found two labels that say the wrong thing.

**The UN's population concept.** The world adapter labelled WPP's figures `resident`, the same as ISTAT's and Eurostat's. WPP 2024's methodology report (section on input data, read 11 December 2026) says that when it picks among a country's census and survey series it prefers "de facto population over the de jure": people present, not people usually resident. WPP's figures are then a cohort-component model fitted to those inputs. For Italy the difference is visible:

| 1 January / census day | WPP 2024 | ISTAT resident | WPP vs ISTAT |
|---|---|---|---|
| 1951 | 46,608,218 | 47,515,537 | −1.9% |
| 1961 | 49,656,095 | 50,623,569 | −1.9% |
| 1981 | 56,604,098 | 56,556,911 | +0.1% |
| 2002 | 57,319,996 | 56,993,270 | +0.6% |
| 2021 | 59,784,236 | 59,236,213 | +0.9% |

(ISTAT's years before 2002 are census days, 10 months later than WPP's 1 January, which explains only about 0.5 points of the 1950s gap.) A gap that shrinks as emigration fell fits "present" being lower than "resident" in a country of emigration; the gap after 2002 reflects ISTAT's census corrections that WPP does not adopt in full. The growth rate of Italy over 1951–2001 is 0.41% a year in WPP and 0.37% in ISTAT.

**The note at 2018/2019.** The note said only that the source changes from the reconstruction to the permanent census. The validation step shows the two agree exactly on 2019 for every municipality, so the *level* does not jump. What changes is how census error enters the series: the reconstruction spreads the 2011 census correction smoothly over 2002–2019, while from 2019 each year carries that year's census and registry corrections in full (ADR 0036). In 2020 they were −56,342 people in Campania (−1.0%) and +3.2% in Prato.

## Options considered

For the UN's concept:

1. **Keep `resident`.** Wrong, and the about panel repeats it.
2. **Label it `present`**, the closest of the three concepts of ADR 0024, and say in the metadata and the about panel that it is mostly de facto and modelled, and differs from national offices.
3. **Add a fourth concept** (`modelled`, say). WPP's figures are already flagged by edition and projection; a new concept would need a format change for one source.

## Choice

- Option 2. `world/adapter.py` writes concept `present`; the manifest's population concept reads "Population on 1 January as modelled by the UN, mostly de facto (present) population; resident population where a country only counts that". The about panel says the UN prefers de facto counts, so for some countries, Italy among them, its figures differ from the national office's.
- The 2018/2019 note is rewritten to say what changes: up to 2019 the 2011 census correction is spread smoothly; from 2019 each year's change includes that year's census and registry corrections, which can be 1% or more in one year.
- The about panel's Italian concept says census day for 1951–2001 and 1 January from 2002, as ADR 0015 already does elsewhere.

## Consequences

- The world's observations change concept; the harmonisation core's rule that one date has one concept still holds, since every country is `present`.
- No figure changes. The map shows a country from the UN and its regions from Eurostat or ISTAT at different zooms, and their colours can differ (Portugal 2019–2025: +0.15% a year in WPP, +1.6% in Eurostat). This review chose not to mix or rescale sources to hide that (options C and D of the review); the about panel now says why.

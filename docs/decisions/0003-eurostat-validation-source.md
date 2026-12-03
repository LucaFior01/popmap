# 0003. Eurostat NUTS 3 population as a validation source

Status: Accepted (4 December 2026), including the 0.1% tolerance and the Sardinia exclusion rule.

## Context

SPEC section 5.2 uses Eurostat `demo_r_pjanaggr3` to cross-check ISTAT-derived provincial totals. These facts were checked against the live API on 3 December 2026.

Query used (one request, about 0.7 MB, no rate limit encountered):

```
https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_r_pjanaggr3
    ?format=JSON&lang=EN&sex=T&age=TOTAL&geoLevel=nuts3
```

What came back:

- Title: "Population on 1 January by broad age group, sex and NUTS 3 region". Dimensions: `freq, unit, sex, age, geo, time`. With the filters above, every dimension except `geo` and `time` has a single value (`A`, `NR`, `T`, `TOTAL`).
- Last data update: 19 November 2026 (in the JSON-stat `updated` field and in the catalogue's `lastUpdate`). Latest period: **2025**. Eurostat is one year behind ISTAT, which already publishes 1 January 2026 (see 0002).
- Coverage for Italy: 101 NUTS 3 values in 1990–1992, none in 1993–1999, partial in 2000–2001, then complete from **2002**.
- **Sardinia appears twice from 2002 to 2016.** The old NUTS 2016 codes ITG25–ITG2C (8 units, labelled "(NUTS 2016)") have values for 1990–2016. The current codes ITG2D–ITG2H (5 units: Sassari, Nuoro, Cagliari, Oristano, Sud Sardegna) have values for 2002–2025. Summing all Italian NUTS 3 codes therefore double-counts about 1.6 million people in 2002–2016. From 2017 only the 5 current codes have values.
- No status flags are set on Italian NUTS 3 values in 2016, 2017, 2024 or 2025. The dataset uses the flags `p`, `e`, `ep` and `b` elsewhere.
- The Italian total of the current-code NUTS 3 regions for 1 January 2025 is 58,943,464.
- The catalogue does not state which NUTS version the `geo` codes belong to. The Sardinian codes match NUTS 2021/2024, and ISTAT's code list gives identical NUTS 3 codes for Italy in NUTS 2021 and NUTS 2024 (checked: columns 'Codice NUTS3 2021' and 'Codice NUTS3 2024'). Treat the version as NUTS 2024, and re-check whenever Eurostat moves to a new version.

## Options considered

1. **Compare at NUTS 3, matching ISTAT UTS to NUTS 3 through the crosswalk.** This is exact everywhere except Sardinia, where the 8 units of 2026 do not nest in the 5 NUTS 3 regions.
2. **Compare at NUTS 2 (regions, plus the two autonomous provinces).** Simpler, but it tests less.
3. **Option 1, plus a separate Sardinia check at NUTS 2 (ITG2).**

## Choice

Option 3.

- Read only the 5-character codes that have a value in the comparison year **and are valid in NUTS 2024**. That drops ITG25–ITG2C even where they have values.
- For each ISTAT UTS outside Sardinia, compare with the NUTS 3 region given by the crosswalk (UTS → NUTS 3 2024 via the ISTAT code list, which nests one-to-one outside Sardinia; verify with a test).
- Exclude the 8 Sardinian UTS from the province-level check, list them by name in the validation report, and compare the Sardinia total against the sum of ITG2D–ITG2H instead.
- Compare years 2002 to Eurostat's latest year.
- **Tolerance:** relative difference ≤ 0.1% per unit and year. Both sources should be the same ISTAT figures, so any larger gap means a pipeline error or a revision.
- **If the test fails, the tolerance is not loosened.** The run fails, and the validation report lists every failing unit and year with the ISTAT value, the Eurostat value, the absolute and relative difference, and the units excluded. This report goes to the owner, who decides what to do. Changing the tolerance needs a new ADR approved by the owner.

## Consequences

- The validation step must know the NUTS 2024 code list. Take it from the ISTAT code list columns. No GISCO download is needed for the PoC.
- The newest ISTAT year (2026) is never cross-checked by Eurostat until Eurostat publishes it. The validation report says so.
- The Eurostat adapter written later for the EU extension can reuse this fetch code, but it is not an adapter in the PoC.

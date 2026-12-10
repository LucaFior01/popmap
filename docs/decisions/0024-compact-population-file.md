# 0024. Population file, format 2: one array of values per unit

Status: Proposed (10 December 2026). Agreed with the work on history before 2002, which uses the same format.

## Context

`population.json` (ADR 0011) holds one row per unit and year, each repeating the unit id, level and flags: about 105 bytes per value, 347 KB for Italy. The Europe scope has about 1,640 map units over 12 years and the World scope about 230 units over 77 years: as rows, those files would be 2 MB and 1.9 MB.

Two other needs:

- Census history (SPEC section 10.1) brings observations that are not on 1 January and not always of resident population. The file must say, for each observation, its exact reference date and its population concept.
- Eurostat has gaps and flags per unit and year (ADR 0022), not only per year as ISTAT's estimate year.
- "Relative to Italy" used the country row. The World and Europe scopes have no single country (ADR 0020).

## Choice

`site/data/<scope>/population.json`, format 2:

```json
{
  "format": 2,
  "scope": "europe",
  "scheme": "nuts",
  "reference_version": "2024",
  "levels": ["country", "nuts2", "nuts3"],
  "observations": [
    {"year": 2014, "ref_date": "2014-01-01", "concept": "resident", "series": "eurostat", "flags": []}
  ],
  "breaks": [],
  "units": [
    {"id": "nuts:2024:nuts3:AT111", "level": "nuts3", "values": [37850, null], "flags": {"1": ["estimate"]}}
  ]
}
```

- `observations` lists the time points, in order. `values[i]` of every unit is its population at `observations[i]`; `null` means no figure. `flags` on an observation apply to every unit (ISTAT's estimate year, UN projections); `flags` on a unit, keyed by position, apply to that unit only (Eurostat's estimates and breaks).
- `concept` is `resident`, `legal` or `present`; `flags` are among `estimate`, `projection`, `interpolated`, `modelled`, `break`.
- `levels` lists the map levels, coarsest first. No total row: "relative to" uses the sum of the units on the map that have a figure in both years. For Italy this equals the national figure (validation checks that provinces and regions add up to Italy).
- The front end turns this into the same lookup as before (`PopulationTable`), so the metrics do not change.

## Consequences

- About 7 bytes per value: Italy's file falls from 347 KB to about 30 KB; Europe and World are 100–200 KB.
- The year sliders step through `observations`, so non-annual series (census years) need no other format change.
- The Italy scope's files move from `site/data/` to `site/data/italy/`; the monthly workflow reads its manifest there.

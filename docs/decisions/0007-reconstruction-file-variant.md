# 0007. Reconstruction 2002–2019: read the per-municipality file variant

Status: Proposed (4 December 2026). If accepted, it amends the file named in 0002 (Bulk downloads, 2002–2018 reconstruction); everything else in 0002 stands.

## Context

ADR 0002 names `PopolazioneEta-Territorio-Comuni.zip` as the source for the intercensal reconstruction and describes its report-style layout, which needs a dedicated parser. The RIC page (`https://demo.istat.it/app/?i=RIC`) also links a second all-municipality file, `PopolazioneEta-SingolaArea-Comuni.zip`. Both were downloaded and compared on 4 December 2026.

| | `Territorio` | `SingolaArea` |
|---|---|---|
| Zipped size | 99.8 MB | 88.2 MB |
| Unzipped | 358 MB, 107 CSVs (one per province, 2017–2025 layout) | 359 MB, 7,914 CSVs (one per municipality, code and name in the file name) |
| Layout | Per year a block; ages 0–100 as columns; each municipality three times (total, males, females); no total column | Ages 0–100 as rows, years as columns; blocks for total, males, females, each ending in a `Totale` row |
| Citizenship | All, Italian, foreign | All, Italian, foreign |

Findings:

- **Both cover 1 January 2002 to 1 January 2019**, not 2002–2018 as 0002 says. The RIC page describes the series as "anni 2002-2019". The 2019 overlap with the POSAS 2019 file can therefore be checked for every municipality from the bulk files, with no SDMX query.
- **Both give identical totals** (all citizens, both sexes) for all 142,452 municipality-years: 7,914 municipalities × 18 years, same set of codes in both.
- In `SingolaArea` the `Totale` row equals the sum of ages 0–100 in every file. `Territorio` has no total column, so its totals are the sum of the ages.
- Both are coded on one later municipality list (7,914 municipalities, the pre-2026 Sardinian codes such as Sassari 090064, Mappano 001316 with 0 until 2016 and 7,101 in 2017). This confirms the 0002 finding that one crosswalk from that list applies to all reconstruction years.
- National totals: 56,993,270 (2002), 59,937,769 (2018), 59,816,673 (2019).

## Options considered

1. **`Territorio`, as 0002 says.** Needs a parser for a report layout: year headers inside the file, three unlabelled repeats of each municipality per year, totals computed from 101 columns.
2. **`SingolaArea`.** Each file is a regular grid with a labelled `Totale` row, so the reader is short and its consistency check (ages add up to `Totale`) uses ISTAT's own total. The municipality code is also in the file name and the title line, which the reader can cross-check.

## Choice

Option 2 (proposed). Same data, a simpler and more checkable reader, and a 12% smaller download. Link discovery stays as in 0002: the URL is read from the RIC page by matching the file name `PopolazioneEta-SingolaArea-Comuni.zip`.

## Consequences

- The reader opens 7,914 small CSVs inside one zip, read directly without extracting to disk.
- SPEC section 5.1 should say 2002–2019 and name the `SingolaArea` file.
- 2019 is in both series. The pipeline uses POSAS for 2019 (the permanent census, consistent with later years) and uses the reconstruction's 2019 only for the overlap check required by SPEC section 5.1.

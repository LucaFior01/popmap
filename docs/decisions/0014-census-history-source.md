# 0014. History before 2002: ISTAT's census series on today's boundaries, kept in the repository

Status: Accepted (10 December 2026), as proposed. Extended by ADR 0016, which adds the yearly reconstructions 1982–2001; the map then shows only the censuses before 1982.

## Context

Mad asked for the map to reach back before 2002: at least after the Second World War, and earlier only if the data is easy to get and integrate. SPEC section 10.1 sketches the extension. Checked against the live sources on 10 December 2026:

| Source | What it has | Usable? |
|---|---|---|
| SDMX `DF_DCSS_POPRES_SERIES_TV_1` ("Resident population – Time series") | Resident population of every municipality at the censuses of 1951, 1961, 1971, 1981, 1991, 2001 and 2011, then 31 December 2018–2024. Already on today's boundaries. | **Yes** |
| SDMX reconstructions `164_346` (1952–1971), `164_347` (1972–1981) | Yearly, Italy, regions and provinces of the time only | Not at municipality level |
| SDMX reconstructions `164_279` (1982–1991), `164_305` (1991–2001) | Yearly, every municipality, on the municipality lists of their time | Possible later (Mad chose census years only for now) |
| 8milaCensus (`ottomilacensus.istat.it`) | Census indicators 1951–2011, legal population rebuilt on 2011 boundaries | Site redirects to a notice page; not reachable |
| Censuses 1861–1936 | Printed volumes, scanned as PDF on `ebiblio.istat.it` | Not machine-readable |

Findings on `DF_DCSS_POPRES_SERIES_TV_1`, from one request for every area (key `A..RESPOP_AV.T.TOTAL.ALL.TOTAL.ALL.ALL`):

- **It is on today's boundaries.** Valsamoggia (037061), created in 2014 by merging five municipalities, has 23,723 people in 1951. Mappano (001316), created in 2017, has 724.
- **One municipality list for every census**: 7,914 codes, the same list as the 2002–2019 reconstruction (ADR 0007), so the same crosswalk row set maps it to the reference geography.
- **The municipalities add up exactly to ISTAT's own figure for Italy** in every census year (47,515,537 in 1951; 56,995,744 in 2001). For Roma, 2001 equals the value the reconstruction dataflow gives for 2001 (2,546,804), which ADR 0002 suspected was the census count.
- **One gap**: Vajont (093052) has no figure for 1951 and 1961. It was founded in 1971 for people displaced by the 1963 Vajont dam disaster. The other municipalities already add up to Italy without it.
- **Census days**, from the dataflow's notes: 4 November 1951, 15 October 1961, 24 October 1971, 25 October 1981, 20 October 1991, 21 October 2001, 9 October 2011.
- **Speed**: the request for every year took 2.5 minutes. The same request limited with `startPeriod=1951&endPeriod=2011` got no answer in 5 minutes (the server closed the connection). A later retry of the full request was cut off mid-transfer.

## Options considered

How to get it into the build:

1. **Fetch it on every build**, in `fetch_population`, like the bulk files. Simple, but every monthly run would depend on one slow SDMX request that sometimes never answers (ADR 0008), to download figures that cannot change.
2. **Download once, keep a small table in the repository.** A command `popmap fetch-census` makes the request, checks the response and writes `data/census/istat_census.csv` (one row per municipality, one column per census, about 300 KB) and `istat_census_source.json` (URL, time, size and SHA-256 of the response). `popmap build` only reads the CSV. SPEC section 3 keeps *raw downloads* out of git because of their size; this is a checked table of 47,000 numbers, not a raw download.

Which censuses:

- **1951–2001.** 2011 is left out: 1 January 2011 is already on the map, and two points 9 months apart would crowd the slider and add nothing.
- **1861–1936**: left out. Only scanned volumes exist, on the boundaries of their time; using them would mean OCR and matching thousands of municipalities by hand. Mad's condition ("only if easy") is not met.

## Choice

Option 2, with the censuses 1951 to 2001.

- Read with `istat/census.py`. Reading checks: every census year present, one figure per municipality and year, the same list of municipalities every year, and the municipalities adding up to ISTAT's national figure in every year. A municipality missing from early years fails the read unless listed in `EMPTY_BEFORE_CREATION` with the reason; Vajont is the only one, and gets 0.
- Each figure keeps its census day as `ref_date` (ADR 0015) and series `census`, concept `resident`.
- The municipality list is found by `match_list_date`, as for the reconstruction.
- A series break is declared between 2001 and 2002: census counts on census day before, ISTAT's 1 January estimates after.

## Consequences

- The build makes no extra request. Refreshing the table is a deliberate, manual `popmap fetch-census`, followed by a commit.
- The manifest lists the census download like any other, so its checksum is visible.
- If ISTAT ever revises the series, nothing notices it automatically. Acceptable for figures that are decades old.
- The yearly reconstructions 1982–2001 stay a possible later step; they need their own crosswalk from the municipality lists of their time.

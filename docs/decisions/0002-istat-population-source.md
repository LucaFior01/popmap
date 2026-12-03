# 0002. ISTAT population: bulk files as primary source, SDMX as cross-check

Status: Accepted (4 December 2026), with the requirements added under "Requirements set on acceptance". The reconstruction file is amended by 0007: `PopolazioneEta-SingolaArea-Comuni.zip`, covering 2002–2019.

## Context

SPEC section 5.1: find the SDMX dataflow(s) for resident population on 1 January by municipality, from 2002 to the latest year. Endpoint `https://esploradati.istat.it/SDMXWS/rest/`, agency `IT1`. Every request in this check was spaced at least 20 seconds apart, to stay under the limit of 5 per minute.

### Dataflow list

`GET /dataflow/IT1` returned 5,051 dataflows (14 MB of XML). Each topic has one dataflow per region plus an "all municipalities" variant. The two relevant families:

| Dataflow ID | DSD | Name (EN) | Use |
|---|---|---|---|
| `164_164_DF_DCIS_RICPOPRES2011_24` | `DCIS_RICPOPRES2011` | Estimated resident population – Years 2002–2019 – All municipalities | 1 Jan 2002 to 1 Jan 2019 (intercensal reconstruction) |
| `22_289_DF_DCIS_POPRES1_24` | `DCIS_POPRES1` | Resident population on 1st January – All municipalities by age | 1 Jan 2019 onward (permanent census) |

Other members of these families, not used: `..._1` (Italy, regions and provinces), `..._3`–`..._23` (one per region), `22_289_DF_DASH_DCIS_POPRES1_1` (dashboard), `22_289_DF_DCIS_POPRES1_25/26` (by marital status). Older reconstructions exist for the roadmap: `164_305` (1991–2001), `164_279` (1982–1991), `164_347` (1972–1981) and `164_346` (1952–1971). `DF_DCSS_POPRES_SERIES_TV_1` ("Resident population – Time series", a census dataflow) is a lead for the 1861 extension (SPEC section 10.1) and was not explored.

### Dimensions (from `GET /datastructure/IT1/<DSD>`)

`DCIS_POPRES1`: `FREQ, REF_AREA (CL_ITTER107), DATA_TYPE (CL_TIPO_DATO15), SEX (CL_SEXISTAT1), AGE (CL_ETA1), MARITAL_STATUS (CL_STATCIV2), TIME_PERIOD`.

`DCIS_RICPOPRES2011`: `FREQ, REF_AREA, DATA_TYPE, AGE, SEX, CITIZENSHIP (CL_CITTADINANZA), TIME_PERIOD`. **The order of AGE and SEX is swapped** compared with POPRES1, so the series key must be built per dataflow, never shared.

### Codes and coverage (from data queries for Roma, 058091)

Total resident population on 1 January:

| Dataflow | Key | Years returned |
|---|---|---|
| `22_289_DF_DCIS_POPRES1_24` | `A.<comune>.JAN.9.TOTAL.99` | 2019–2026 |
| `164_164_DF_DCIS_RICPOPRES2011_24` | `A.<comune>.JAN.TOTAL.9.TOTAL` | 2001–2019 |

- `DATA_TYPE=JAN` is population on 1 January, `SEX=9` is total, `AGE=TOTAL` is all ages, `MARITAL_STATUS=99` is total, `CITIZENSHIP=TOTAL` is all citizenships. The reconstruction dataflow also carries a demographic balance (`DEC`, `LBIRTH`, `DEATH`, `REGM`, …), which the pipeline does not need.
- **2026 is flagged `OBS_STATUS=e`** (estimate) in POPRES1. 2019–2025 have no flag. The flag must be carried into `population.json`, and the interface should mark the latest year as provisional.
- In the reconstruction dataflow, `TIME_PERIOD=2001` with `DATA_TYPE=JAN` has a note (`TIPO_DATO15__JAN_N2`), and its value (2,546,804 for Roma) differs from 31 December 2001. The dataflow's demographic balance starts on 21 October 2001 (census day), so this value is probably the census count on 21 October 2001, not 1 January. **Not used**: the PoC starts at 2002. Confirm the note's meaning in codelist `CL_POPOLA_NOTE` before the 1861 extension.
- **The 2019 join is seamless for Roma:** the reconstruction's 1 January 2019 equals the permanent census's 1 January 2019 (2,820,219 in both). The reconstruction was built to end on the census figures, so the break SPEC section 5.1 expects at 2018/2019 is spread back over 2002–2018 rather than appearing as a jump. **Not yet checked for all municipalities.** The pipeline will compare the two dataflows' 2019 values for every municipality and record any differences.
- Codes in POPRES1 data for Roma carry `NOTE_REF_AREA=FILTER__ITE4`. Its meaning is not yet checked.

### Performance

- `availableconstraint` for either "all municipalities" dataflow timed out after 300 seconds, twice. It cannot be used to discover coverage.
- A wildcard query for one municipality across all ages and sexes (2,448 observations) took 97 seconds. The reconstruction query for one municipality with AGE and SEX fixed took 17 seconds.
- **All municipalities, one year** (key `A..JAN.9.TOTAL.99`, `startPeriod=endPeriod=2025`): **timed out after 900 seconds** with no response. SDMX cannot deliver the national municipal table in one request.
- One region, one year (Lombardy, `22_289_DF_DCIS_POPRES1_6`, same key): **HTTP 500** after about 2 minutes, body "Error executing generated SQL and populating SDMX model". The per-region route fails server-side too.
- No 429 or block was seen. Ten SDMX requests were made in total, never closer than 20 seconds apart.

### Bulk downloads on demo.istat.it (checked as the SPEC fallback)

Links read from `https://demo.istat.it/app/?i=POS` and `?i=RIC`. No rate limit is documented for this host. Each file is one plain GET.

- **2019 onward, "POSAS".** `https://demo.istat.it/data/posas/POSAS_<YYYY>_it_Comuni.zip`, one file per year. The year selector offers 2019 to 2026. Size for 2026: 4.6 MB zipped, 27.6 MB unzipped, one CSV, `POSAS_2026_it_Comuni.csv`. Layout: UTF-8 with BOM, semicolon-separated. The first line is a title ("Popolazione residente per età e sesso al 1° gennaio 2026 (stima)"; "(stima)" matches the SDMX `e` flag). Then the header `"Codice comune";"Comune";"Età";"Totale maschi";"Totale femmine";"Totale"`, then one row per municipality and single year of age. Per-province and per-region variants also exist.
- **2002–2018 reconstruction.** `https://demo.istat.it/data/ricostruzione/PopolazioneEta-Territorio-Comuni.zip`, 99.8 MB zipped. It holds 107 CSVs, one per province of the 2017–2025 layout (`PopolazioneEta-Territorio-ComuniProvincia_<Name>.csv`). The layout is report-style, not tidy: title lines, then for each year a block headed `"Tutte le cittadinanze - Anno: <YYYY> - Provincia: <Name>"`. Within each block, ages 0–100 are columns and each municipality appears three times (total, males, females; checked: Torino 2002 age 0 is 6,863 = 3,468 + 3,395), each sub-block followed by a `;Totale;…` row. It needs a dedicated parser with tests. A methodological note is published alongside (`Nota_metodologica_Ricostruzione2002_2018.pdf`).
- **The reconstruction is coded on one later municipality list, not on each year's list.** Mappano (001316), created in 2017, appears in every year from 2002 with all values 0. Its residents are still counted in the municipalities it was carved from. So the 2002–2018 input needs a single crosswalk from that code list to 1 January 2026, not one per year. Still to confirm: whether municipalities that merged before 2019 appear as their successor, which is expected because the province layout is the 2017 one.

## Options considered

1. **SDMX for everything,** one request per year per dataflow. Ruled out: the national request times out.
2. **Bulk downloads from `demo.istat.it`:** 8 small POSAS files plus one 100 MB reconstruction zip, cached by content hash. Monthly runs only re-download POSAS files whose content has changed.
3. **SDMX per region dataflow** (`..._3` to `..._23`). Ruled out: the Lombardy test returned a server error. It would also have meant about 525 requests from GitHub Actions on shared IPs, where the 5-per-minute budget may already be spent.

## Choice

**Option 2 as the primary source**, because it is the only route that is fast, complete and not exposed to the SDMX block. **SDMX stays as a small cross-check and release detector**: a few single-municipality queries per run (for example Roma) confirm that the bulk numbers match the dissemination database and reveal when ISTAT has published a new year. Release detection could also use the year selector on the POS page. Single-municipality SDMX queries with fully specified keys took 17–97 seconds, so the cross-check should stay at two or three municipalities per run.

### Requirements set on acceptance

1. **Fully automated.** The pipeline finds and downloads every bulk file itself, with no manual step. File URLs are discovered by reading the links on the demo.istat.it pages (`app/?i=POS` and `app/?i=RIC`), not built from a hard-coded pattern. If the page layout changes so that no link is found, the run fails with a clear message and keeps the last good data.
2. **A checksum per file in the manifest.** For every downloaded file, `manifest.json` records the source URL, the retrieval time, the size in bytes and a SHA-256 checksum. The raw cache is keyed by the same checksum, so an unchanged file is never stored twice and a changed file is always detected.
3. **New yearly files detected on the scheduled run.** The monthly run compares the years offered on the POS page with the years in the last manifest. A new year, or a known file whose checksum changed (a revision), triggers a rebuild and a pull request whose summary names the new or revised files. If nothing changed, the run ends without opening a pull request.

## Consequences

- The series-break flag (SPEC section 6) still exists as metadata: 2002–2018 are reconstruction estimates, 2019 onward are census counts. Expect a methodological difference rather than a level jump. The tooltip wording should say "different method" rather than "break" unless the all-municipality check finds jumps.
- SPEC section 7 describes `fetch_population` as "download by year" from SDMX. It becomes "download the bulk file per year, plus one reconstruction file". The throttle, cache and retry logic still apply.
- `sdmx1` has not yet been evaluated against this endpoint. With SDMX reduced to a cross-check, plain `httpx` is probably enough; decide in its own ADR.
- The licence for the demo.istat.it files must be checked and stated in the README. It was not verified in this pass.

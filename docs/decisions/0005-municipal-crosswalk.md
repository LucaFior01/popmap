# 0005. Municipal crosswalk: sources and weighting rule

Status: Accepted (4 December 2026), including option 1 for partial transfers.

## Context

Every year's municipal population has to be re-expressed on the 7,896 municipalities of 1 January 2026 (0001). Sources checked on 3 December 2026:

**SITUAS public API.** SITUAS (`situas.istat.it`) documents a public JSON API on its "Dettaglio API" page: 77 reports, each called by a report ID `pfun` plus a date `pdata` (or a period `pdatada`/`pdataa`). Base URL: `https://situas-servizi.istat.it/publish/`. Three services per report:

- data: `reportspooljson?pfun=<id>&pdata=<dd/mm/yyyy>`
- record count: `reportspooljsoncount?...`
- column metadata: `anagrafica_report_metadato_web?...`

Relevant reports (IDs read from the SITUAS API page, not from memory):

- **129, "Variazioni amministrative e territoriali dei comuni dal 1991".** 2,356 events in total. Each row links a municipality to its counterpart (`PRO_COM_T` → `PRO_COM_T_REL`), with an event type, the legal act and the effective date (`DATA_INIZIO_AMMINISTRATIVA`). Event types: CS creation, ES extinction, CD rename, AQES absorption of abolished municipalities, AP change of parent unit (changes the code), RN renumbering, CE/AQ cession/acquisition of part of a territory, CECS cession of territory to form a new municipality.
- 103, "Comuni con variazioni territoriali", and 105, "Comuni con variazione del codice statistico": narrower views of the same events. Not needed if 129 is used.
- 61, "Elenco dei codici e delle denominazioni delle unità territoriali", valid 1 January 1948 to today. This is the municipality list at any date, used for the reference list at `pdata=01/01/2026`.

Events from 2002 to 1 January 2026, by type: AP 549, CS 324, ES 338, RN 222, CE 146, AQ 146, CD 40, AQES 20, CECS 6.

**Partial transfers (CE/AQ/CECS).** SITUAS gives no population for the transferred part. Of the 151 partial cessions between 2002 and 1 January 2026:

- Only **2 cross a UTS boundary**: Posada (Nuoro) and Budoni (then Olbia-Tempio) swapped land on 13 February 2011. The legal-act text stored with this event describes a different swap (Arborea–Terralba). This is a data error in SITUAS, to be reported to ISTAT.
- The 6 CECS events form 3 new municipalities, each inside a single province: Baranzate (from Bollate, 2004, Milano), Mappano (from Borgaro, Caselle, Leinì and Settimo, 2017, Torino) and Misiliscemi (from Trapani, 2021).

**Other files.**

- The Sardinia old-to-new code file (`Codici-statistici-e-denominazioni-delle-unita-amministrative-della-Sardegna.zip`, CSV and XLSX, 377 municipalities) gives the new code, the previous code and the previous province for every Sardinian municipality. SITUAS 129 should contain the same pairs as AP events in 2026. Use the file as a cross-check, not as a second source.
- The xlsx with "Variazioni" in its name on the codes page (`Variazioni-amministrative-e-territoriali-dei-comuni-Anni-1991-2025.xlsx`) contains only counts of events by region. It cannot be used for the crosswalk.

## Options considered for partial transfers

1. **Ignore partial transfers (weight 1 to the municipality's own successor).** People stay with the municipality that reported them. Exact at UTS and region level, except for the Posada–Budoni swap, which was land with very few residents. Wrong at municipal level for the years before a CECS split: Mappano would show zero before 2017.
2. **Population-share weights for CECS splits.** Weight = the new municipality's share of the parent's population in the first year after the split. This requires knowing how much each parent gave, which SITUAS does not record. For Mappano, which had four parents, the data cannot pin it down without the founding act.
3. **Area-share weights.** No area data for the transferred parts, and area is a poor proxy for people.

## Choice

Option 1 for the PoC, written so that option 2 can be added later without changing the harmonisation core:

- The crosswalk table has the columns `(source_code, valid_from, valid_to, ref_code, weight, method)`. In the PoC every weight is 1 and `method` is `"identity"`, `"merge"`, `"recode"` or `"partial_ignored"`.
- The property test "weights sum to 1 per source municipality-year" holds by construction.
- A validation check lists every partial transfer that crosses a UTS boundary (today only Posada–Budoni) in the run report, so a new one cannot slip in unseen.
- Events dated after the reference date are excluded. SITUAS already lists 2026 events (for example the Castegnero Nanto merger, 21 February 2026) that must not affect a 1 January 2026 reference.

## Consequences

- Municipality-level maps (SPEC section 10.3) will need option 2 first. That work starts by collecting the founding acts for Baranzate, Mappano and Misiliscemi.
- SITUAS is a third ISTAT host. Its rate limits are unknown. Use the same throttle as SDMX (one request every 15 seconds) and the same raw cache.
- The 2002–2018 reconstruction is already coded on a single later municipality list (0002: Mappano appears with zeros from 2002). So for those years the crosswalk is applied once, from that list to 1 January 2026, rather than year by year. The POSAS files from 2019 onward are presumably on each year's own list, which must be verified on the first real run.
- Building the chain (for example a municipality recoded in 2006, merged in 2016 and recoded again in Sardinia in 2026) is done by following events forward in date order until the reference date. Test it with known chains.

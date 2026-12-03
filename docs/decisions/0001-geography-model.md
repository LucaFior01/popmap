# 0001. Geography model: reference geography and unit identifiers

Status: Accepted (4 December 2026), as proposed.

## Context

Population change can only be compared on a fixed geography (SPEC section 4). Italian municipalities merge, are renamed, change province and are renumbered every year: SITUAS lists 2,356 such events since 1991, 386 of them in 2026 alone, most of which come from the reform of Sardinia's provinces (see 0005).

Facts checked on 3 December 2026:

- The latest ISTAT boundary set is at **1 January 2026** (`Limiti01012026_g.zip`, see 0004). It has 20 regions, 110 supra-municipal units ("unità territoriali sovracomunali", UTS) and 7,896 municipalities.
- Sardinia's new provincial set-up **came into force on 1 January 2026**, not in 2025 as SPEC section 4.2 says. The law dates from 2025; the units exist from 2026. Sardinia went from 5 units (Sassari, Nuoro, Cagliari, Oristano, Sud Sardegna) to 8: Città metropolitana di Sassari (312), Gallura Nord-Est Sardegna (113), Nuoro (114), Oristano (115), Ogliastra (116), Medio Campidano (117), Città metropolitana di Cagliari (318), Sulcis Iglesiente (119). Every one of Sardinia's 377 municipalities received a new code (for example Sassari 090064 → 112050).
- The ISTAT municipality list on istat.it (`Elenco-comuni-italiani.xlsx`) is "as of the latest change", currently 21 February 2026 (7,894 municipalities). It already includes two mergers that took effect after 1 January 2026 (Lirio into Montalto Pavese on 31 January; Castegnero and Nanto into Castegnero Nanto on 21 February). It is not a snapshot at 1 January.
- The same file carries NUTS 2021 and NUTS 2024 codes for every municipality, and numeric municipality codes under each historical province layout (103 provinces 1995–2005, 107 in 2006–2009, 110 in 2010–2016, 107 in 2017–2025).
- Eurostat's NUTS 3 data for Italy uses 5 Sardinian units (ITG2D–ITG2H), so the 2026 Sardinian provinces have no NUTS 3 equivalent (see 0003).

## Options considered

1. **NUTS codes as primary key.** Rejected for the reasons in SPEC section 4.2. The check above confirms the Sardinia mismatch.
2. **ISTAT codes at the latest boundary date (1 January 2026) as the reference.** Every year's municipal data is re-aggregated onto the 7,896 municipalities of 1 January 2026, then summed to the 110 UTS and the 20 regions.
3. **ISTAT codes at the "current" date (whatever the latest code list says).** Rejected: it drifts within the year, does not match any published boundary file, and population is always published at 1 January.

## Choice

Option 2.

- A unit is identified by `(scheme, version, code)`. For the PoC: `scheme = "istat"`, `version = "2026-01-01"`, and `code` is the ISTAT code at that date: 6-character `PRO_COM_T` for municipalities, 3-digit `COD_UTS` for the province level, 2-digit region code. The exported `unit_id` string is `istat:2026-01-01:<level>:<code>`, so it is unambiguous on its own.
- **The province level is the UTS, not the historical province.** In the boundary file, `COD_UTS` is the code of the province, metropolitan city or free consortium (for example Roma = 258, Sassari CM = 312), while `COD_PROV` keeps the historical province code (58, 112). The UTS is what ISTAT and Eurostat publish statistics for, so it is the level shown on the map.
- The reference version is a configuration value, read from the newest boundary file the pipeline finds. It is not hard-coded. When ISTAT publishes `Limiti01012027_g.zip`, the reference moves to 2027-01-01 and the crosswalk is rebuilt.
- The list of reference municipalities comes from SITUAS at the reference date (report 61, `pdata=01/01/2026`; see 0005), never from the "current" Excel list.
- Each unit carries mapped attributes: parent UTS, region, country, and NUTS 2 and NUTS 3 codes **in NUTS 2024**, taken from the ISTAT code list. For the 8 new Sardinian units, the NUTS 3 attribute is null and a note says why. Their municipalities do map to NUTS 2024 codes, but a 2026 province can straddle two NUTS 3 regions. For example, the new Città metropolitana di Cagliari takes 53 municipalities from the old Sud Sardegna.

### Adapter interface (sketch, to be written as a Python `Protocol`)

```python
class GeographyAdapter(Protocol):
    scheme: str                                   # "istat", later "nuts"
    def reference_version(self) -> str: ...       # e.g. "2026-01-01"
    def units(self) -> Units: ...                 # units and hierarchy at the reference version
    def population(self, years: Sequence[int]) -> Observations: ...  # unit, ref_date, concept, value, flags
    def boundaries(self) -> GeoDataFrame: ...     # reference geography, projected CRS
    def crosswalk(self) -> Crosswalk: ...         # (source_code, valid_from, valid_to) -> (ref_code, weight)
    def metadata(self) -> SourceMetadata: ...     # URLs, licence, release id, concept, date convention
```

Each observation stores its exact reference date (`2026-01-01`), not only a year, so census dates can be added later (SPEC section 10.1).

## Consequences

- Earlier years show 110 provinces, including the 8 new Sardinian ones, even though those did not exist then. The about panel must say: "All years shown on 1 January 2026 boundaries."
- The Eurostat check (0003) cannot compare Sardinia at province level. It compares the Sardinia regional total instead and lists the 8 units as excluded.
- Every year ISTAT publishes a new boundary set, the reference version changes and all unit IDs change version. Shared URLs that contain unit IDs need to tolerate this. Decide in the URL-state design; probably store codes without the version.

# 0004. ISTAT boundary files

Status: Accepted (4 December 2026), as proposed. The area tolerance is amended by 0009: 0.2% instead of 0.1%.

## Context

SPEC section 5.3 asks for ISTAT's "Confini delle unità amministrative a fini statistici", generalised version, UTM 32N. Checked on 3 December 2026.

- The download links are listed on the ISTAT page `https://www.istat.it/notizia/confini-delle-unita-amministrative-a-fini-statistici-al-1-gennaio-2018-2/` (the old `istat.it/it/archivio/222527` address redirects there). The page title still says 2018, but the page lists every year.
- Generalised files exist for every 1 January from 2002 to 2026, **except 1 January 2011**. For 2011 and 2021 the page gives only census-date sets (`Limiti2011_g.zip`, `Limiti2021_g.zip`). The PoC only needs the reference year, so this gap does not matter now. The pipeline must not assume one file per year.
- URL pattern, as found on the page (not to be built by string formatting, see Choice):
  - 2022 onward: `.../confini_amministrativi/generalizzati/<YYYY>/Limiti0101<YYYY>_g.zip`
  - 2002–2020: `.../confini_amministrativi/generalizzati/Limiti0101<YYYY>_g.zip`
- `Limiti01012026_g.zip`: 10.45 MB, last modified 6 March 2026. It contains four shapefiles: `Com01012026_g`, `ProvCM01012026_g`, `Reg01012026_g` and `RipGeo01012026_g`.
- **The file names end in `_WGS84`, but the `.prj` says `WGS_1984_UTM_Zone_32N`.** "WGS84" in the name refers to the datum. The coordinates are projected UTM 32N (EPSG:32632), which is what SPEC asks for. There is no separate UTM download for recent years.
- Attribute fields:
  - Regions (20 records): `COD_RIP, COD_REG, DEN_REG, Shape_Leng, Shape_Area`. Bilingual official names are present (for example "Valle d'Aosta/Vallée d'Aoste").
  - ProvCM (110 records): `COD_RIP, COD_REG, COD_PROV, COD_CM, COD_UTS, DEN_PROV, DEN_CM, DEN_UTS, SIGLA, TIPO_UTS, Shape_Leng, Shape_Area`. `COD_UTS` is the join key (0001).
  - Municipalities (7,896 records): `OBJECTID, COD_RIP, COD_REG, COD_PROV, COD_CM, COD_UTS, PRO_COM, PRO_COM_T, COMUNE, COMUNE_A, CC_UTS, Shape_Leng, Shape_Le_1, Shape_Area`. `PRO_COM_T` is the 6-character code. `COMUNE_A` is the name in the other language, where there is one.
- DBF text is encoded in UTF-8 (checked at byte level: "Agliè" is stored as `Agli\xc3\xa8`). But the zip has no `.cpg` file and the DBF language-driver byte is 0, so a reader that guesses will decode it as Latin-1 and garble accented names. Always pass `encoding="utf-8"` explicitly when reading, and test that a known accented name round-trips.

## Options considered

1. Build region and province shapes by dissolving the municipal layer.
2. Use ISTAT's own region and ProvCM layers.

## Choice

Option 2 for display, plus a test that dissolving the municipal layer by `COD_UTS` gives the same set of codes and the same areas within 0.1%. ISTAT's layers are the official generalisation. The test catches any mismatch between layers.

- The boundary URL is discovered at run time by reading the links on the ISTAT page and picking the newest `Limiti0101YYYY_g.zip`. Hard-coded URL patterns would break the next time ISTAT moves the folder, which it has already done once (2022).
- Areas and centroids are computed in EPSG:32632, after asserting that the `.prj` really is UTM 32N.
- Simplification settings for `mapshaper`: separate ADR, written once the real file sizes are measured.

## Consequences

- The boundary set fixes the reference version (0001). A new `Limiti01012027_g.zip` triggers a full rebuild.
- The licence for the boundary files must be checked and stated in the README. It was not verified in this pass.

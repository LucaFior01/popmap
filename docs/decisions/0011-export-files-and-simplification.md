# 0011. Site data files and TopoJSON simplification

Status: Accepted (4 December 2026). The owner accepted it together with every proposal made while completing the PoC.

## Context

SPEC section 7 lists the files the export step writes to `site/data/`. Section 5.3 asks for one TopoJSON file per level, simplified with mapshaper to under about 500 KB, with shared borders preserved and an ADR on the setting. Section 8.7 asks for a first load under about 1 MB of data.

ISTAT's generalised 2026 boundaries, converted to GeoJSON in WGS84, are 5.6 MB for the 110 provinces and 2.9 MB for the 20 regions. Measured with mapshaper 0.8 on 4 December 2026 (`-simplify P weighted keep-shapes`, quantization 1e5):

| Vertices kept | Provinces | Regions |
|---|---|---|
| 10% | 100 KB | 53 KB |
| 15% | 136 KB | 74 KB |
| 25% | 203 KB | 115 KB |
| 40% | 302 KB | 175 KB |

## Options considered

1. **Keep 15%.** Province borders stay recognisable at the zoom levels of a whole-country map. Together with the population table (about 350 KB) the first load is about 570 KB, which leaves headroom for gzip-less hosting and later additions.
2. **Keep 40%.** About 300 KB per province file, within the 500 KB target, but the total first load (about 830 KB) is close to the 1 MB budget for detail nobody sees at country scale.
3. **Simplify each layer to a vertex count** instead of a percentage. Steadier if ISTAT changes its generalisation, but harder to read and reason about.

## Choice

Option 1. Each level is simplified on its own (`-simplify 15% weighted keep-shapes`), so no shape disappears, and written with `quantization=1e5` (a grid of about 10 m across Italy). Both values are constants in `export.py`. The step fails if a file exceeds 500 KB.

The files:

- **`population.json`**: an object with `reference_version`, `years`, `estimate_years`, `breaks` (the 2018/2019 method change, with an English and an Italian note) and `rows`, the tidy table SPEC section 7 describes: `unit_id`, `level`, `year`, `population`, `flags` (`["estimate"]` for ISTAT's provisional year). It holds regions, provinces and Italy; Italy is needed for the "relative to Italy" toggle. Municipalities are not exported.
- **`region.topo.json`, `province.topo.json`**: one TopoJSON object, `units`, per file. Each shape carries `unit_id`, `code`, `name` (the official name from ISTAT's boundary file, with bilingual forms), `parent` and its centroid `cx`, `cy` in degrees. The centroid is computed in UTM 32N on the unsimplified shape (SPEC section 8.3) and only then converted.
- **`manifest.json`**: generation time, reference geography, population concept, years, breaks, sources with their licences, the validation summary, the size and SHA-256 of each exported file, and every downloaded file's record.

The step runs only when the last validation report passed, and checks that each TopoJSON file holds exactly its level's units in `population.json`.

## Consequences

- mapshaper is a Node.js tool. It is a development dependency of the site (`site/package.json`), so one `npm ci` in `site/` installs it for the pipeline too. Node.js must be on the PATH of whoever runs `popmap export` or `popmap build`.
- The data files are committed with the site. The monthly run changes them through a pull request (SPEC section 7).

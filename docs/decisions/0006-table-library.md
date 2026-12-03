# 0006. Table library: pandas

Status: Proposed (4 December 2026). SPEC section 3 leaves this choice to the implementer.

## Context

SPEC section 3 asks for pandas or polars, with Parquet for internal storage. The tables are small: about 7,900 municipalities × 25 years, a few hundred thousand rows at most even before aggregation. Speed does not decide this.

## Options considered

1. **pandas.** `geopandas`, which SPEC requires for the boundaries, is built on pandas, so pandas is already a dependency. It is the library the owner is most likely to have met, and its idioms (group by, merge, pivot) map directly onto Stata's `collapse` and `merge` and R's `dplyr`.
2. **polars.** Faster and stricter about types, with a cleaner expression API. But it would be a second table library next to the pandas inside geopandas, with conversions at every boundary between population tables and geometry.

## Choice

pandas, for one table library across the whole pipeline and familiarity for the reader.

To get back some of polars' strictness:

- Codes (municipality, UTS, region) are always read as strings, never numbers, so leading zeros survive (`001001`, not `1001`).
- Populations are `int64`. A conversion that would produce floats (for example a merge that introduces missing values) is treated as an error, not silently accepted.
- Every function that returns a table states its columns in its docstring, and tests check them.

## Consequences

- `pyarrow` is a dependency, for Parquet.
- If performance ever matters (the municipality-level extension, SPEC section 10.3), revisit this in a new ADR.

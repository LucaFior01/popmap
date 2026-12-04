# 0009. Boundary layer check: area tolerance 0.2%

Status: Accepted (4 December 2026). The owner chose option 1 from the report on the failing check. Amends 0004.

## Context

ADR 0004 keeps ISTAT's own region and ProvCM layers for display. It checks them against the municipal layer: the municipal areas, summed by `COD_UTS` (and by `COD_REG`), must match the upper layer's codes, and areas must agree within 0.1%.

On the real `Limiti01012026_g.zip` (checked 4 December 2026):

- All 110 UTS codes and all 20 region codes match between the layers.
- Regions: all within 0.02% (largest: Liguria +0.020%).
- UTS: the median difference is 0.015%. **5 of 110 exceed 0.1%:**

| UTS | Difference (municipal sum vs. official layer) |
|---|---|
| Prato | −0.132% |
| Lodi | −0.128% |
| Monza e della Brianza | −0.121% |
| Biella | −0.114% |
| Gorizia | +0.112% |

The next largest are Trieste (+0.095%) and Terni (+0.082%).

All five are among the smallest provinces. This fits each layer being generalised separately: the gap comes from simplifying the border, so it grows with border length while the area shrinks. It is not a coding error: the code sets match exactly. The area comparison cannot catch every misassigned municipality anyway, at 0.1% or at 0.2%. Many municipalities are a smaller share of their province than either tolerance. Its job is to catch layers that do not describe the same territory, such as a wrong or mismatched file.

## Options considered

1. **Raise the tolerance to 0.2%** for both the UTS and region comparisons. The code-set comparison stays exact.
2. **Dissolve municipalities into provinces and regions** (0004's option 1). The layers then agree by construction, but the outlines are no longer ISTAT's official generalisation.
3. **Keep 0.1% and list the 5 provinces as known exceptions**, failing only on new ones. The exception list would need updating with each new boundary file.

## Choice

Option 1: 0.2%. This leaves a margin of about 1.5 times the largest observed difference (0.132%). A mismatched or wrong layer would still fail it. The cartogram scales each unit relative to its own outline, so differences of this size do not change the map.

## Consequences

- `AREA_TOLERANCE` in `istat/boundaries.py` becomes 0.002, and the error message states the tolerance in use.
- If a future boundary file exceeds 0.2%, the run fails and the differences are reported to the owner, as before. The tolerance is not raised again without a new ADR.

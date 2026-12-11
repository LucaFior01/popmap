# 0038. Colour: a square-root ramp on each side of the scale

Status: Accepted (11 December 2026). The owner approved it after a short evaluation of the options.

## Context

ADR 0030 colours each side of "no change" linearly, from neutral to the side's end. Growth rates are skewed: in almost any period a few places (the Gulf states, or Equatorial Guinea's oil boom in Africa) sit far beyond the rest. The outlier rule (ADR 0025) only clips when the largest value is more than twice the 98th percentile, which a handful of high values can still pass. In "Africa doubles" (2000–2023, colours fitted to Africa) the top of the scale is +6.4% a year, set by Equatorial Guinea's early-2000s rates, while the typical African country grew about 2.6%: most of the continent reached only 40% of the purple ramp, and the owner found the map flat.

## Options considered

1. **More colour stops.** Doesn't help: the problem is where the values sit on the scale, not how many colours it has.
2. **Quantile classes.** Maximum contrast, but a colour would mean a different value in every period, which breaks Play and comparison between stories.
3. **Symlog.** Similar in effect to a square root, but needs an arbitrary linear-zone constant.
4. **A square-root ramp on each side.** Colour follows the square root of the share of the side's range. Zero, sign and order are kept; small and middle values spread out; extremes are compressed.
5. **Apply a transform per story only.** The same colour would then read differently in different stories.

## Choice

Option 4, for every map, story and measure. The legend bar stays linear in value with true tick values, so its colours visibly bunch near zero, which shows the transform honestly. Classed scales cut each side into four equal steps of the ramp, so in value the classes narrow towards no change (boundaries at 1/16, 4/16 and 9/16 of the side).

## Consequences

- Equal colour steps are no longer equal value steps: +1% to +2% looks like a bigger difference than +4% to +5%. The legend gives the true values.
- Small differences near zero are amplified. In Italy from 2019, the yearly census corrections of a few tenths of a percent show more; the census-correction toggle (ADRs 0034–0036) is the remedy for that.
- The typical place now reaches the middle of its side's ramp instead of its pale start.

# 0030. Colour: annualised growth rate by default, a lopsided diverging scale, one scale for every layer

Status: Accepted (11 December 2026). The owner accepted it in review of the pull request. The owner raised the problem and agreed to the approach in discussion on 11 December 2026. Amends ADRs 0013 and 0025; keeps ADR 0027.

## Context

The owner pointed out that over long periods (1950 to 2024, say) most countries look grey, and that a symmetric scale is wrong when growth reaches ×10 but nothing declines by a similar factor. The numbers on 1950–2026, world map, % change:

- 229 countries; the median grew ×3.8 (+282%), the 98th percentile ×27, the largest ×159.
- Only 8 shrank, the most to ×0.33 (−67%).
- The scale ran from −1,049% to +1,049% (the 98th percentile, ADR 0025). The median sat about a quarter of the way along the growth side, so it was pale. Half the legend showed declines that cannot happen: nothing can lose more than 100%.

A second constraint comes from ADR 0029: one map now shows countries, regions and provinces at once, for periods of any length, and a place must keep its colour as you zoom.

## Options considered

What to colour by:

1. **% change** (as now). Unbounded above, bounded at −100% below, and longer periods give bigger numbers.
2. **Log of the growth factor**, ln(P_t / P_b). Doubling and halving are the same distance from zero, but it is unfamiliar to read.
3. **Annualised growth rate**, (P_t / P_b)^(1/(t − b)) − 1. A monotone transform of option 2 divided by the length of the period, so doubling and halving are close to symmetric, and periods of different lengths, or a country and a province, read on the same scale. Familiar: "+1.8% a year". On 1950–2026: from −1.4% to +6.9% a year, median +1.8%.

How to spread the colours:

- **A. Symmetric** about no change (as now).
- **B. Lopsided**: no change stays the neutral colour; each side runs from neutral to its full colour over its own range. The legend is drawn to scale, with zero off-centre, so a short side looks short.
- **C. Quantiles**: equal numbers of units per colour. Every colour gets used, but equal colour steps no longer mean equal differences.

## Choice

Option 3 as the default measure, with scale B.

- **Default measure: annualised growth rate.** % change and the index remain in the measure menu, with the same lopsided scale. Absolute change leaves the menu: one colour scale for China and Gorizia would be meaningless (ADR 0029). It stays in the hover card and the CSV.
- **Each side's range** is the largest deviation from no change on that side, over every unit of every layer that exists for the period, and every comparison year on the slider's side of the base year (ADR 0027). If that is more than twice the side's 98th percentile, the side stops at the 98th percentile and the few units beyond it take the end colour, marked ≤ or ≥ (ADR 0025, now applied to each side on its own). The ratio is 2 rather than ADR 0025's 3 because each side is a smaller sample: on 2014–2025 one Bulgarian NUTS 3 region at −5.9% a year, 2.8 times the 98th percentile, would otherwise have set the whole decline side and left Italy's provinces almost neutral.
- **Short periods and the growth rate.** A rate over one or two years is far more extreme than over ten (one bad year in a small region). For the growth rate, comparison years less than five years from the base are left out of the scale, unless the chosen period is that short itself. The scale therefore stays fixed while the slider moves, except within five years of the base.
- **A floor for the short side**: at least a tenth of the long side and at least a small absolute amount (0.1% a year, 1% for % change, 1 index point). Without it, three provinces declining by 0.01% would be painted in the deepest orange.
- **One scale for all layers.** World countries, NUTS regions and provinces share it, so a place keeps its colour through the zoom.
- **Classed scale**: four equal classes on each side of no change, instead of nine symmetric classes.
- **Colours**: still orange for decline and purple for growth (ColorBrewer PuOr, safe for the common forms of colour blindness), interpolated in Lab space from a neutral that matches the theme (ADR 0031): a warm light grey on the light theme, a dark grey on the dark one, where stronger colours are lighter instead of darker.
- **No data** is drawn with a diagonal hatch, not a flat grey, so it cannot be mistaken for "no change".

## Consequences

- The two sides of the legend are no longer comparable colour for colour. A light orange may be −0.2% a year while the same lightness of purple is +1%. The legend, drawn to scale with ticks, says so, and the card always gives the number.
- ADR 0027 still holds: the scale changes only when the comparison year crosses the base year.
- Old links with `metric=absolute` open on the default measure.

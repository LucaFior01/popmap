# 0027. Colour domain: only the comparison years on the slider's side of the base year

Status: Accepted (10 December 2026), as proposed. Amends ADR 0013.

## Context

ADR 0013 fixes the colour domain for a base year to the largest change over every comparison year, so the colours don't shift while the slider moves. Since the census years were added (ADRs 0014–0015), Italy's years run from 1951. For a recent base year, the comparisons back to 1951 now set the domain, and recent periods look pale. On the province map, % change:

| Base year | Domain over every year | Domain over the years from the base on |
|---|---|---|
| 2002 | ±51.1% | ±17.1% |
| 2014 | ±55.9% | ±11.6% |
| 2020 | ±56.5% | ±6.2% |

From a 2014 base, the change to 2026 uses barely a fifth of the colour range.

## Options considered

1. **Keep ADR 0013.** Recent periods stay pale on Italy, and on any future map with a long history.
2. **Refit the domain to each comparison year.** Every period gets full contrast, but the colours change while the slider is dragged, and the same colour means different things from one step to the next. ADR 0013 rejected this.
3. **Fit the domain to the comparison years on the same side of the base year as the slider.** Moving forward from the base, the domain covers the base year and later years. Moving backward, it covers the base year and earlier years.

## Choice

Option 3. The domain stays fixed while the slider moves on one side of the base, and changes only when the slider crosses it. Looking back from a recent base year (for example 2014 to 1951) is rare, and it still gets a full scale of its own.

## Consequences

- A forward comparison from a recent base year now has full contrast on every map. The World (from 1950) and Europe (from 2014) scales tighten the same way when the base year isn't the first.
- When the slider crosses the base year, the colours rescale once. The legend always shows the current domain.
- The ADR 0025 outlier rule applies within the chosen years, as before.

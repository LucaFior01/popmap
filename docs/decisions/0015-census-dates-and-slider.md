# 0015. Census years on the map: exact dates, a snapping slider, no interpolation

Status: Accepted (10 December 2026), as proposed. Amended by ADR 0016: from 1982 the figures are yearly, so the census-to-yearly break moves to 1981/1982 and the join check covers 1981, 1991 and 2001.

## Context

ADR 0014 adds six census years (1951–2001) in front of the yearly series that starts on 1 January 2002. SPEC section 10.1 leaves three questions open:

1. The censuses were taken in October or November, not on 1 January. 4 November 1951 to 1 January 2002 is 50.16 years, not 51.
2. Between censuses there are no figures. The year slider must either step only through years that have figures, or invent the years between them.
3. Census counts on census day and ISTAT's 1 January estimates are not the same kind of figure.

The file format agreed with the World and Europe work (ADR 0024) already gives every observation its own `ref_date` and keeps a year label, and the sliders step through the list of observations.

## Options considered

Dates:

- **A. Treat every census as 1 January of its year.** Simple, and wrong by 10 months for each census. Between 2001 and 2002 the map would show 2.5 months of change as a whole year.
- **B. Keep the exact date and measure time between dates in years.** The annualised rate uses `decimal_year(ref_date)`: the year plus the fraction of it already gone (4 November 1951 is 1951.84). The slider and tooltips keep the year label (1951) with the full date shown in the tooltip.

Years between censuses:

- **Interpolate** (for example geometric growth between censuses), with interpolated years flagged. Makes the slider look continuous, but four out of five points on it would be made up, and the colours of made-up years look exactly as reliable as real ones.
- **Snap**: the slider steps through the observations that exist: 1951, 1961, 1971, 1981, 1991, 2001, 2002, 2003, … 2026.

## Choice

- **Dates: B.** `metrics.py` and `metrics.ts` gain `decimal_year`; `annualised_rate` takes the two times in years. With figures on 1 January the result is unchanged. Shared test cases include a census-to-yearly case (1951-11-04 to 2002-01-01).
- **No interpolation; the slider snaps** to the observation list. Mad agreed to 10-year steps (10 December 2026).
- **A break between 2001 and 2002**, so any comparison that spans it shows the warning: "Up to 2001 figures are census counts on census day; from 2002 they are ISTAT's estimates for 1 January." The two sources agree closely at the join: 2,474 people apart nationally, and on the run of 10 December 2026 every province within 0.35% (Prato +0.35%, Oristano −0.23%).
- **A validation check, `census_join`**: every province's 1 January 2002 must be within **1%** of its 2001 census. Two and a half months of change is far below that, so a failure means the census table landed on the wrong municipalities, not a real change.
- Series breaks are keyed by year label (`before`, `after`); the year label is unique within a scope (ADR 0024), so this is unambiguous.

## Consequences

- The play button steps 10 years at a time before 2001 and one year at a time after, so the animation speeds up through history. A constant time per frame is the simplest choice; time-proportional playback can come later if it reads badly.
- The cartogram over 75 years: from 1951 to 2026 Prato grows 2.3 times, Monza e Brianza 2.2, Latina and Roma 2.0, while Enna and Rovigo fall to 62–63% and Isernia to 67%. Non-contiguous overlaps get larger around Florence, Milan and Rome. Re-evaluate once the history is on the live site (SPEC section 10.1).
- The front end must pass `decimal_year(ref_date)` of the base and comparison observations to the rate, and the year labels to `spansBreak`.

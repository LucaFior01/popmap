# 0033. The population cartogram opens on the world, and falls back to a wider place

Status: Accepted (11 December 2026), as proposed. The owner asked for the first rule on 11 December 2026.

## Context

Since ADR 0029 the colour map is one continuous map: zooming in fades in Europe's and Italy's regions, and the zoom decides which place is "in focus". The population cartogram (ADR 0028) shows one place at a time, and took the place in focus. Two things went wrong:

- Picking the cartogram while zoomed on Europe opened Europe's cartogram, and zooming out did not bring the world back: the cartogram is a flat picture with no hand-over.
- Europe's figures start in 2014. With a period such as 1950–2026, Europe's cartogram has nothing to show, and the site silently kept the colour map, so the click looked broken.

## Options considered

1. **Keep the place in focus and add a message** when it has no cartogram for the period.
2. **Open the cartogram on the world**, whatever the zoom; Europe and Italy stay one click away with the place buttons. Zoom-based switching between places belongs to the colour map only.
3. **Hand over between cartograms by zoom**, as the colour map does. The cartogram moves places away from their position, so where "Europe" begins on the world cartogram is not well defined.

## Choice

Option 2, which the owner chose, plus a safety net from option 1:

- Clicking "Population" always opens the world's cartogram, whole.
- If the place picked with the buttons has no figures for both years (Europe before 2014, Italy before 1951), the cartogram shows the nearest wider place that has (Italy, then Europe, then the world), the place buttons mark the place actually shown, and a note says so.

Amended on 11 December 2026, at the owner's choice: in the cartogram view, the Europe and Italy buttons are greyed out while that place has no figures for both chosen years, instead of being clickable and falling back to the world. The fallback stays for links that name such a place.

## Consequences

- A click on "Population" always shows a cartogram.
- A link that names a place and the cartogram (`focus=europe&map=population`) still opens that place's cartogram, if it has figures for the period.

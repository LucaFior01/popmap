# 0026. One zoomable map that hands over between World, Europe and Italy

Status: Superseded by ADR 0029 (11 December 2026). Was accepted on 10 December 2026, as proposed. Builds on ADR 0020; the three scopes stay separate datasets.

## Context

ADR 0020 made World, Europe and Italy three maps picked with a control. The owner asked whether they could be one world map that gains detail in Europe and Italy. Taken literally, that means one picture holding countries, NUTS regions and ISTAT provinces at once, and it has four problems:

- **Years.** The three levels of detail coexist only where the sources overlap (2014–2025). Elsewhere Europe and Italy would have to fall back to countries.
- **Measures.** Absolute change cannot compare China with a province.
- **Unit size.** Small units vary more than big ones, so the detailed parts would look more dramatic only because their pieces are smaller.
- **Screen size.** On a world map 960 pixels wide Italy is about 40 pixels across, so the detail cannot be seen without zooming anyway.

## Options considered

1. **One mixed map**, as above, restricted to 2014–2025 and to relative measures.
2. **Separate maps, as now**, switched with a control: honest, but they feel like three sites.
3. **Separate maps behind one zoom.** Every map can be zoomed and panned. Zooming far enough into Europe on the world map hands over to the Europe map at the same place and scale, and the same for Italy inside Europe. Zooming back out hands back. Picking a map with the control animates the same zoom.

## Choice

Option 3. Each scope keeps its own data, years, levels and projection (ADRs 0020–0025), so nothing in the pipeline changes.

- **Zoom and pan**: mouse wheel, pinch, dragging, and +, − and reset buttons for keyboards. On a phone one finger still scrolls the page and two fingers zoom.
- **Hand-over in**: when the view's centre is inside the next map's area and the next map would be drawn at at least 85% of its own full size, the page switches to it. The areas are Europe (25° W to 45° E, 34° N to 72° N) inside the world and Italy (6.5° E to 18.6° E, 35.5° N to 47.1° N) inside Europe.
- **Hand-over out**: when a map is zoomed out below 60% of its full size, the page switches to the wider map. The gap between 85% and 60% stops the page from flickering between two maps.
- **Same place, same scale**: the new map is opened at the zoom that puts the same longitude and latitude at the centre and keeps the same number of pixels per kilometre there. The projections differ (ADR 0023), so the shapes change slightly at the hand-over; a short fade covers it.
- **Years**: each map keeps its own years. At a hand-over each chosen year moves to the nearest year the new map has, and a note says so (Europe's regions start in 2014).
- **Level**: the closest level is kept: Italy's regions and provinces become NUTS 2 and NUTS 3 and back; otherwise the new map's default level is used.

## Consequences

- One new dependency, `d3-zoom`, from the same D3 family as the rest of the site.
- The zoom is not saved in the link; a link opens the map it names at full size.
- Outlines keep a constant thickness at any zoom.
- The hand-over logic is pure functions in `site/src/zoom.ts`, tested without a browser.

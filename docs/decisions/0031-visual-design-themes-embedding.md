# 0031. Visual design: a full-bleed map, a type pairing, light, dark and system themes, and an embed mode

Status: Accepted (11 December 2026). The owner accepted it in review of the pull request. The owner asked for a portfolio-quality look and a light / dark / system switch on 11 December 2026.

## Context

The page was a form of controls beside a 600-pixel map: on a 1,440 × 900 screen the map used about a sixth of the window. It will be shown in a portfolio site, so it must look finished on its own and also sit inside another page.

## Options considered

Layout:

1. **Full-bleed map** filling the window, with the title, legend, years and details as floating panels over it.
2. **Article layout**: a wide map as the hero image of a page of text. Calmer, but less of an explorable tool.
3. **Scrollytelling**: text that drives the map as you scroll. The most striking, but a much larger piece of work, and it needs writing that does not exist yet.

Theme: light only, dark only, or both with a switch.

## Choice

Option 1, with both themes.

- **Layout.** The map fills its container. Over it: top left, a kicker with the period, a headline and one line of explanation, then World / Europe / Italy buttons that fly the map there and show where you are; top right, the language and theme switches, the about button and the legend; bottom centre, a dock with play, a two-handled year slider, the map type and a settings menu (measure, relative, classed scale); bottom left, a card with the unit under the pointer: name, source, rate, both populations and a small line of its population over time; bottom right, zoom buttons. Notes (series breaks, projections, missing detail) sit under the headline. Nothing over the map changes size when the view changes, so nothing jumps. On a phone the headline shrinks, the explanation hides and the dock spans the width.
- **Type.** Fraunces (a variable serif, SIL Open Font License) for the headline and the unit's name in the card; Inter (variable, OFL) for everything else, with tabular figures so numbers do not jiggle while they change. Both are bundled with the site from the `@fontsource-variable` packages, so no font comes from a third-party server. The browser downloads only the Latin subsets, about 85 KB.
- **Themes.** Light ("paper": warm off-white, cool grey sea) and dark (blue-black). A three-way switch, Light / Dark / System, stored in the browser (`localStorage`), not in the link, because it is a preference of the viewer and not part of what is shown. System follows `prefers-color-scheme`, including when it changes. Colours are CSS custom properties on the map's root element; the canvas reads them from there, so the stylesheet is the only place they are set.
- **Motion.** Colours and cartogram sizes change over 0.5 s; the World / Europe / Italy buttons fly along d3's smooth zoom path (van Wijk and Nuij 2003). With `prefers-reduced-motion` every change is immediate.
- **Embedding.** All styles are scoped under one `.popmap` element, and the map sizes itself to that element, not to the window (`ResizeObserver`). `?embed=1` hides the headline and explanation (the host page has its own), keeps the controls, and makes one finger scroll the host page on a phone while two fingers move the map. The README gives the `<iframe>` to use.

## Consequences

- The old form of radio buttons and number boxes is gone. Every setting still has a keyboard-operable control, and the year sliders are standard range inputs.
- Two new dependencies, the two font packages.
- The site has no light or dark mode of its own outside the map; the host page decides around the iframe.

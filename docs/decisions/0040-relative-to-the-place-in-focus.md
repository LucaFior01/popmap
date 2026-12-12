# 0040. "Relative to" compares with the place in focus: the world, the EU or Italy

Status: Accepted (11 December 2026). The owner asked for "relative to Italy" when the map is on Italy.

## Context

"Relative to the world" (ADR 0013, amended by ADR 0030) divides each unit's growth by the world's. Zoomed into Italy, that says little: almost every province is "below the world" because the world grew much faster than Italy. What a reader of the Italian map wants to know is which provinces grew faster or slower than Italy.

## Choice

The reference follows the place in focus, the same place the headline names:

- **Italy in focus**: Italy, the total of ISTAT's regions.
- **Europe in focus**: the EU, the total of Eurostat's NUTS 2 regions in the 27 member states. Not the whole Europe map: it also holds Turkey, the Western Balkans and EFTA, and Turkey alone (85 million people, growing fast) would pull the yardstick away from what "Europe" means to most readers.
- **Otherwise**: the world.

If the focused place's source doesn't cover both years (Europe before 2014), the reference falls back to the world, as the map itself does. The reference total takes ISTAT's corrections out when that option is on (ADR 0036), as each unit does.

The whole map uses one reference at a time, so a country outside Italy is also coloured relative to Italy when Italy is in focus; the colour scale stays one scale (ADR 0030). The checkbox, the legend's title and end words, the headline line, the card and the CSV column (`index_relative_to_<world|eu|italy>`) all name the reference. When zooming changes the focus, the map is recoloured once the movement stops.

## Consequences

- Zooming in or out with "relative to" on can change every colour, as the reference changes. The labels change with it.
- Units outside the focused place, relative to it, are rarely meaningful (Germany relative to Italy); they are still drawn, so the map stays complete.

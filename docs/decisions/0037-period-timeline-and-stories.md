# 0037. One period timeline, and stories that jump to a period and place

Status: Accepted (11 December 2026). The owner approved the control and the list of stories on 11 December 2026, and asked that each story fit the colours to what it shows.

## Context

Since ADR 0029 the dock has two native range inputs laid over one track: one for the base year, one for the comparison year. It works, but:

- The years are printed apart from the handles ("Base year 1951 … Comparison year 1971"), so the eye has to match each label to its handle.
- To move a period (1951–1971 to 1961–1981) both handles must be dragged in turn.
- The handles can cross. The map then shows change "going back in time" (ADR 0027), which a note has to explain, and which nobody asked for.
- Two overlapping native inputs need a trick (the thumb nearer the pointer is raised) to let either handle be grabbed where they meet.

Separately, the map holds several well-known demographic stories (Italy's economic miracle, the depopulation of the South, the east–west divide in Europe's regions, Africa's growth), but a visitor has to know the period and the place to find them. And when they do, the colours are often pale: the scale is fitted to every unit on the map (ADR 0030), so on 1951–1971 the Gulf states set the top of the scale at +9.2% a year and Lombardy's +1.2% barely shows.

## Options considered

For the control:

1. **Keep the two inputs**, and only move the year labels onto the thumbs.
2. **One custom timeline** with two handles that cannot cross, the years written on the handles, decade ticks under the track, and the span between the handles draggable to slide the whole period. Each handle is an ARIA slider with keyboard steps.
3. **A start-year slider and a duration selector.** Simpler for a slide, but the end year, which Play moves, becomes indirect.

For the stories:

1. **Links in the About dialog.** Cheap, but hidden.
2. **A "Stories" menu in the dock.** Each story sets the period and the map type, flies to a place, and fits the colours to the places the story is about. Touching any control afterwards is ordinary free exploration.
3. **A guided, step-by-step tour.** More engaging, but much more to build and maintain, and it takes control away from the visitor.

For the colours of a story:

1. **Keep the whole map's scale.** Stories about small places look pale.
2. **Fit to the units in the story's region**, by a rule on each unit's code: Italian units, Italy's southern regions, the Eastern European countries and their NUTS regions, African countries, the Arabian Peninsula. A bounding box alone would put the Gulf into Africa's scale.
3. **Fit to whatever is on screen**, at every pan. The colours would change as the map moves, which ADR 0030 ruled out.

## Choice

Option 2 for the control, option 2 for the stories, option 2 for their colours.

- The timeline runs from the first to the last year any layer has (1950–2026). The start handle stays free; the handles stop at each other, so the start is never after the end. Old links whose comparison year is before the base year open with the two years swapped.
- Play moves the end handle from the start year to the latest year, as before, but through the years of the place in focus when the start is one of them. Before 2002 that is Italy's census years: stepping through every world year would hide Italy's provinces between censuses and show the country instead.
- Play's pace depends on the number of steps (amended 11 December 2026, after the owner found the census-year stories too fast): about 16 seconds in all, but no step shorter than 0.3 s or longer than 2.2 s. The colours change over the first half of each step and then hold, so each year can be read.
- Under a fit, units outside the region are faded most of the way to "no change": they were left out of the scale, so their colours would mostly sit at its ends and pull the eye away.
- The fitted region is part of the state and of the URL (`fit=africa`), so a story can be shared as a link. It stays while the years change (Play works inside a story), and is dropped when the visitor picks World / Europe / Italy, resets the zoom, pans the centre of the map out of the region, or clicks "use the whole map's scale" in the note that says the colours are fitted.
- Clicking or tapping a place pins its card, at the owner's request, so it stays on screen while Play runs and its figures follow the years. A click on the same place, on the sea, the card's × or Escape unpins it. The pinned place keeps its outline on the map.
- The headline says what is plotted (amended 11 December 2026, at the owner's request): "Where people live" stays the title, and the line under it gives the measure, the place in view and the period, e.g. "Average change per year · Italy · 1951–1981". It follows the measure, the zoom and Play.
- A story is shown as chosen in the menu while the period, the map type and the fitted region all match it; there is no separate "story" state.

The owner chose the list. Japan's decline and Spain's immigration boom were left out because the map has only national figures for them, and India overtaking China because the world story already shows it. Eastern Europe's decline became a story about all of Europe's regions, so it shows all the regional data. The seven stories (titles in both languages in `site/i18n/`):

| Story | Period | Place and colours | Map |
|---|---|---|---|
| Italy's economic miracle | 1951–1981 | Italy | colour |
| Italy since 2002 | 2002–2026 | Italy | colour |
| The South empties | 2016–2026 | Southern Italy and the islands (ISTAT regions 13–20) | colour |
| Europe, region by region | 2014–2025 | Every NUTS region (Italy's own units for Italy), not the countries around them | colour |
| Africa doubles | 2000–2023 | African countries | colour |
| The Gulf boom | 1950–2023 | Arabian Peninsula | colour |
| The world since 1950 | 1950–2023 | World, whole scale | colour |

The world stories end in 2023: the UN figures for 2024–2026 are projections. Italy before 2002 has only census years, so the miracle runs to 1981 rather than 1971, at the owner's request: four census years instead of three, so Play has more than two steps. The theme holds: the boom and the decade after it.

## Consequences

- ADR 0027's "slider's side of the base year" is now always the forward side from the controls; the backward case remains for nothing but its tests.
- The "backwards" note is gone.
- The timeline is drawn with plain elements, not native inputs, so its keyboard and screen-reader behaviour is ours to keep: arrows step a year, Page Up/Down ten, Home/End go to the ends.
- A story's facts are claims about the data. The blurbs say only what the committed figures show; if a data revision changes the picture, the blurb must be checked.
- Adding a story is one entry in `stories.ts` plus its strings.

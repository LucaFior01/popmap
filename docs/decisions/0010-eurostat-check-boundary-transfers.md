# 0010. Eurostat check: transfers between provinces that Eurostat does not back-cast

Status: Accepted (4 December 2026), option 1. The owner accepted it together with every proposal made while completing the PoC.

## Context

ADR 0003 compares each province outside Sardinia with its NUTS 3 region, every year from 2002 to Eurostat's latest (2025). It allows a 0.1% difference, and a failure goes to the owner without loosening the tolerance.

First real run, 4 December 2026 (Eurostat updated 19 November 2026):

- 2,408 of 2,448 province-years match Eurostat **exactly**. Sardinia's regional total also matches exactly in all 24 years.
- **40 fail, all of them Pesaro e Urbino (ITI31) and Rimini (ITH59), 2002–2021.** The differences are equal and opposite: Pesaro e Urbino is 2,416–2,676 lower than Eurostat and Rimini the same amount higher, 0.72%–0.86% of each.
- In every one of those years, the gap equals the combined population of **Montecopiolo and Sassofeltrio**. These two municipalities moved from Pesaro e Urbino to Rimini (from Marche to Emilia-Romagna) on 17 June 2021, which SITUAS records as AP events.

The pipeline puts every year on the 1 January 2026 boundaries (ADR 0001), so it counts both municipalities in Rimini from 2002. Eurostat counts them where they were at the time until 2021 and in Rimini from 2022.

Eurostat does not treat every transfer this way. The seven municipalities of Alta Valmarecchia moved along the same border in 2009 (17,315 people in 2002) and leave no gap: Eurostat's Rimini includes them in every year. Which transfers Eurostat back-casts cannot be read from either source, so it has to be observed.

The difference does not come from the pipeline. It is a difference in definition between the two series, but under ADR 0003 the check fails.

## Options considered

1. **Adjust Eurostat for listed transfers, then compare at 0.1% as before.** This ADR lists each transfer Eurostat does not back-cast: the municipalities, the NUTS 3 region they left, the one they joined, and the last year Eurostat counts them in the old one. Before comparing, the check moves those municipalities' harmonised population from one Eurostat value to the other. Today the list has one entry (Montecopiolo and Sassofeltrio: ITI31 to ITH59, up to 2021), and the adjusted values match exactly. Any other gap, or a listed transfer that no longer explains its gap, still fails.
2. **Compare Pesaro e Urbino and Rimini together for 2002–2021.** Simpler. But in those years neither province is checked on its own.
3. **Exclude Pesaro e Urbino and Rimini for 2002–2021** and list them as excluded, as is done for Sardinia's provinces. The weakest option: 40 province-years go unchecked.

## Recommendation

Option 1. The check stays at full strength: after the adjustment, every compared value is expected to match exactly, and the 0.1% tolerance is unchanged. Each exception is explained by named municipalities whose population the pipeline computes itself, not by a number typed into the code. If ISTAT or Eurostat later revise the series so the gap closes, the check fails and the entry has to be removed. That is deliberate: the list must stay true.

## Consequences

- `validate.py` gets a short table of transfers, mirroring this ADR. The report lists every adjustment it made, with the municipalities and the number of people moved, next to the comparison.
- A new transfer of this kind makes the run fail. The report then shows a gap equal to the population of the municipalities involved, and adding them to the list needs an update to this ADR, approved by the owner.

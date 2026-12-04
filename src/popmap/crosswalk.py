"""Map every municipality code that ever held data onto the reference municipalities (ADR 0005).

The crosswalk has one row per *lifetime* of a code: the period in which the
code stood for one municipality. Most codes have one lifetime, but ISTAT has
reused 48 codes (Sardinia's codes were changed in 2006 and given back in
2016, for example), so a code alone does not identify a municipality; a code
and a date do.

Columns, as fixed by ADR 0005:

- `source_code`: the 6-digit code.
- `valid_from`: first day the code was in force (ISO date), or empty if it
  already was before 1991, where SITUAS's events begin.
- `valid_to`: the day the code stopped being in force, or empty if it still
  is on the reference date. The lifetime is [valid_from, valid_to).
- `ref_code`: the reference municipality its people are found in on the
  reference date, reached by following the code's events forward in time.
- `weight`: always 1 in the PoC (ADR 0005, option 1).
- `method`: how exact the mapping is, the least exact case winning:
  `partial_ignored` (part of the territory changed hands between 2002 and
  the reference date, and the people in it are left where ISTAT counted
  them), then `merge` (the municipality was absorbed or fused), `recode`
  (only its code changed) and `identity`.

A population table dated 1 January of year Y is on one of two lists: the
one in force at the end of 31 December of year Y-1, or the one at the end of
1 January Y, after that day's events. ISTAT is not consistent. On the real
files, POSAS 2019, 2020, 2024 and 2026 leave out their 1 January events
(which is why POSAS 2026 still has Sardinia's old codes while the 1 January
2026 boundaries have the new ones), but POSAS 2023 includes its 1 January
merger. So the list is not assumed: `match_list_date` finds the one that
fits a file's codes exactly, and fails if neither does.

Only events up to and including the reference date are used: SITUAS already
lists later ones (the Castegnero Nanto merger of 21 February 2026).
"""

from dataclasses import dataclass

import pandas as pd

from popmap.istat.situas import MOVES, PARTIAL_TRANSFERS

FIRST_DATA_DATE = "2002-01-01"  # the earliest population data (the reconstruction)
METHOD_ORDER = ["partial_ignored", "merge", "recode", "identity"]  # least exact first


class CrosswalkError(ValueError):
    """The events cannot be turned into a consistent crosswalk."""


@dataclass(frozen=True)
class Lifetime:
    """One period in which a code was in force; `None` means open at that end."""

    code: str
    valid_from: str | None
    valid_to: str | None

    def in_force_at_end_of(self, date: str) -> bool:
        """True if the code was in force at the end of `date` (ISO)."""
        started = self.valid_from is None or self.valid_from <= date
        return started and (self.valid_to is None or self.valid_to > date)


def lifetimes(events: pd.DataFrame, reference_codes: set[str]) -> list[Lifetime]:
    """Every lifetime of every code, from the events and the reference list.

    A code starts a lifetime when a CS event creates it or an RN or AP
    event gives it to a municipality; it ends one when an ES, RN or AP event
    leads away from it. A code in the reference list with no events has one open lifetime.
    """
    moves = events[events["event_type"].isin(MOVES)]
    # An ES target is either created the same day (a CS row says so) or already
    # exists (an absorption, AQES); only CS, RN and AP bring a code into force.
    recoded = events[events["event_type"].isin(["RN", "AP"])]
    starts = pd.concat(
        [
            recoded[["related_code", "date"]].set_axis(["code", "date"], axis=1),
            events.loc[events["event_type"] == "CS", ["code", "date"]],
        ]
    )
    ends = moves[["code", "date"]]
    changes = pd.concat([starts.assign(kind="start"), ends.assign(kind="end")]).drop_duplicates()

    result: list[Lifetime] = []
    for code, rows in changes.groupby("code"):
        rows = rows.sort_values("date")
        if rows["date"].duplicated().any():
            raise CrosswalkError(f"Code {code} both starts and ends on {rows['date'].iloc[0]}")
        start: str | None = None
        expecting = rows["kind"].iloc[0]
        for date, kind in zip(rows["date"], rows["kind"], strict=True):
            if kind != expecting:
                raise CrosswalkError(f"Code {code}: two {kind}s in a row, the second on {date}")
            if kind == "start":
                start = date
                expecting = "end"
            else:
                result.append(Lifetime(str(code), start, date))
                expecting = "start"
        if expecting == "end":  # still in force
            result.append(Lifetime(str(code), start, None))

    touched = set(changes["code"])
    result += [Lifetime(code, None, None) for code in sorted(reference_codes - touched)]
    return result


def crosswalk_from_events(
    events: pd.DataFrame, reference_codes: set[str], reference_date: str
) -> pd.DataFrame:
    """Build the crosswalk onto the municipalities in force on `reference_date`.

    `events` is report 129 as read by `istat.situas.parse_events`;
    `reference_codes` is report 61 for the reference date. Raises
    `CrosswalkError` if the events do not lead exactly to that list.
    """
    events = events[events["date"] <= reference_date]
    spans = lifetimes(events, reference_codes)

    in_force = {span.code for span in spans if span.valid_to is None}
    if in_force != reference_codes:
        raise CrosswalkError(
            f"Following the events does not give the reference list of {reference_date}: "
            f"only from events {sorted(in_force - reference_codes)[:5]}, "
            f"only in the list {sorted(reference_codes - in_force)[:5]}"
        )

    moves = events[events["event_type"].isin(MOVES)]
    next_move = {  # (old code, date) -> (new code, event type); one per key (checked in tests)
        (code, date): (related, kind)
        for code, date, related, kind in zip(
            moves["code"], moves["date"], moves["related_code"], moves["event_type"], strict=True
        )
    }
    partial = events[
        events["event_type"].isin(PARTIAL_TRANSFERS) & (events["date"] >= FIRST_DATA_DATE)
    ]
    partial_dates = partial.groupby("code")["date"].apply(list).to_dict()
    by_code: dict[str, list[Lifetime]] = {}
    for span in spans:
        by_code.setdefault(span.code, []).append(span)

    def lifetime_at_end_of(code: str, date: str) -> Lifetime:
        matches = [span for span in by_code.get(code, []) if span.in_force_at_end_of(date)]
        if len(matches) != 1:
            raise CrosswalkError(f"Code {code} is not in force once on {date}: {matches}")
        return matches[0]

    rows = []
    for span in spans:
        kinds: set[str] = set()
        current = span
        while True:
            seen = partial_dates.get(current.code, [])
            if any(_within(date, current) for date in seen):
                kinds.add("partial_ignored")
            if current.valid_to is None:
                break
            new_code, kind = next_move[(current.code, current.valid_to)]
            kinds.add("merge" if kind == "ES" else "recode")
            current = lifetime_at_end_of(new_code, current.valid_to)
        method = next((m for m in METHOD_ORDER if m in kinds), "identity")
        rows.append((span.code, span.valid_from, span.valid_to, current.code, 1.0, method))

    table = pd.DataFrame(
        rows, columns=["source_code", "valid_from", "valid_to", "ref_code", "weight", "method"]
    )
    return table.sort_values(["source_code", "valid_from"], na_position="first", ignore_index=True)


def _within(date: str, span: Lifetime) -> bool:
    """True if `date` falls in the lifetime (inclusive at both ends: an event on the
    day a code ends still changed the territory it had)."""
    return (span.valid_from is None or span.valid_from <= date) and (
        span.valid_to is None or date <= span.valid_to
    )


def codes_in_force(crosswalk: pd.DataFrame, date: str) -> pd.DataFrame:
    """The crosswalk rows for the codes in force at the end of `date` (ISO).

    For population on 1 January of year Y, pass 31 December of year Y-1.
    """
    started = crosswalk["valid_from"].isna() | (crosswalk["valid_from"] <= date)
    not_ended = crosswalk["valid_to"].isna() | (crosswalk["valid_to"] > date)
    return crosswalk[started & not_ended]


def list_candidates(year: int) -> list[str]:
    """The two dates whose list a table dated 1 January `year` can be on, preferred first."""
    return [f"{year - 1}-12-31", f"{year}-01-01"]


def match_list_date(crosswalk: pd.DataFrame, codes: set[str], year: int) -> str:
    """The date whose list of codes in force equals `codes`, for a table dated 1 January `year`.

    Raises `CrosswalkError` with the differences if neither candidate
    matches: the file is then on a list the crosswalk cannot explain.
    """
    differences = []
    for date in list_candidates(year):
        listed = set(codes_in_force(crosswalk, date)["source_code"])
        if listed == codes:
            return date
        differences.append(
            f"list of {date}: only in the file {sorted(codes - listed)[:5]}, "
            f"only in the crosswalk {sorted(listed - codes)[:5]}"
        )
    raise CrosswalkError(
        f"The municipality codes of the {year} table match no list: " + "; ".join(differences)
    )


def cross_uts_partial_transfers(events: pd.DataFrame, reference_date: str) -> pd.DataFrame:
    """Partial transfers between 2002 and the reference date whose two sides were in different UTS.

    ADR 0005 ignores partial transfers, which is exact at UTS level only when
    both sides are in the same UTS. These are the exceptions, for the run
    report. On the data of 4 December 2026: Posada and Budoni, 2011.
    """
    window = (events["date"] >= FIRST_DATA_DATE) & (events["date"] <= reference_date)
    crossing = events[
        window
        & events["event_type"].isin(["CE", "CECS"])
        & (events["uts"] != events["related_uts"])
    ]
    return crossing[["date", "code", "name", "uts", "related_code", "related_name", "related_uts"]]

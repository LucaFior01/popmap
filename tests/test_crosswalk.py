"""Tests for the crosswalk, on real SITUAS events chosen to cover every case (ADR 0005).

The excerpt holds the whole history of a few municipalities:

- Sassari: renumbered on 1 January 2026, the reference date itself.
- Aggius: code 090001 until 2006, 104001 until 2016, 090001 again (a reused
  code), then 113001 from 2026.
- Budoni: 091014, 104009, 090091, 113009, and a land swap with Posada (a
  different UTS) and San Teodoro in 2011.
- Moransengo and Tonengo: merged into a new municipality in 2023.
- Spera, Strigno, Villa Agnedo: merged into new Castel Ivano in 2016, which
  then absorbed Ivano-Fracena.
- Mappano: formed in 2017 from parts of four municipalities.
- Castegnero and Nanto: merged on 21 February 2026, after the reference date.
"""

from pathlib import Path

import pandas as pd
import pytest

from popmap.crosswalk import (
    CrosswalkError,
    codes_in_force,
    cross_uts_partial_transfers,
    crosswalk_from_events,
    match_list_date,
)
from popmap.istat.situas import parse_events

FIXTURES = Path(__file__).parent / "istat" / "fixtures"
EVENTS = parse_events((FIXTURES / "situas_129_excerpt.json").read_text(encoding="utf-8"))
REFERENCE_DATE = "2026-01-01"
# What the excerpt's municipalities are on 1 January 2026. San Teodoro (104023)
# and Vallecrosia (008063) only have events that keep their code in the excerpt.
REFERENCE = {
    "112050", "113001", "113009", "114043", "005122", "022240", "001316",
    "001028", "001063", "001130", "001265", "024027", "024071", "104023", "008063",
}  # fmt: skip


@pytest.fixture(scope="module")
def crosswalk() -> pd.DataFrame:
    return crosswalk_from_events(EVENTS, REFERENCE, REFERENCE_DATE)


def rows(crosswalk: pd.DataFrame, code: str) -> list[tuple[object, ...]]:
    found = crosswalk[crosswalk["source_code"] == code]
    columns = ["valid_from", "valid_to", "ref_code", "method"]
    return [tuple(None if pd.isna(v) else v for v in row) for row in found[columns].to_numpy()]


def test_recode_on_the_reference_date_is_applied(crosswalk):
    assert rows(crosswalk, "090064") == [(None, "2026-01-01", "112050", "recode")]
    assert rows(crosswalk, "112050") == [("2026-01-01", None, "112050", "identity")]


def test_reused_code_has_one_row_per_lifetime(crosswalk):
    assert rows(crosswalk, "090001") == [
        (None, "2006-01-01", "113001", "recode"),
        ("2016-04-28", "2026-01-01", "113001", "recode"),
    ]
    assert rows(crosswalk, "104001") == [("2006-01-01", "2016-04-28", "113001", "recode")]


def test_chain_of_recodes_with_a_land_swap_on_the_way(crosswalk):
    assert rows(crosswalk, "091014") == [(None, "2006-01-01", "113009", "partial_ignored")]
    assert rows(crosswalk, "090091") == [("2016-04-28", "2026-01-01", "113009", "recode")]


def test_mergers_into_a_new_and_into_an_existing_municipality(crosswalk):
    assert rows(crosswalk, "005079") == [(None, "2023-01-01", "005122", "merge")]
    assert rows(crosswalk, "022178") == [(None, "2016-01-01", "022240", "merge")]
    assert rows(crosswalk, "022099") == [(None, "2016-07-01", "022240", "merge")]
    assert rows(crosswalk, "022240") == [("2016-01-01", None, "022240", "identity")]


def test_partial_transfer_marks_the_ceding_municipality(crosswalk):
    assert rows(crosswalk, "001028") == [(None, None, "001028", "partial_ignored")]
    assert rows(crosswalk, "001316") == [("2017-04-18", None, "001316", "identity")]


def test_events_after_the_reference_date_are_ignored(crosswalk):
    assert rows(crosswalk, "024027") == [(None, None, "024027", "identity")]
    assert "024129" not in set(crosswalk["source_code"])


def test_every_weight_is_one_and_every_target_is_a_reference_unit(crosswalk):
    assert (crosswalk["weight"] == 1.0).all()
    assert set(crosswalk["ref_code"]) <= REFERENCE


def test_lists_in_force_either_side_of_a_1_january_event(crosswalk):
    before = set(codes_in_force(crosswalk, "2025-12-31")["source_code"])
    after = set(codes_in_force(crosswalk, "2026-01-01")["source_code"])
    assert "090064" in before and "112050" not in before
    assert after == REFERENCE


def test_list_date_is_found_from_the_codes(crosswalk):
    before_merger = set(codes_in_force(crosswalk, "2022-12-31")["source_code"])
    after_merger = set(codes_in_force(crosswalk, "2023-01-01")["source_code"])
    assert match_list_date(crosswalk, before_merger, 2023) == "2022-12-31"
    assert match_list_date(crosswalk, after_merger, 2023) == "2023-01-01"
    with pytest.raises(CrosswalkError, match="only in the file \\['999999'\\]"):
        match_list_date(crosswalk, after_merger | {"999999"}, 2023)


def test_reference_list_that_the_events_do_not_lead_to_is_refused():
    with pytest.raises(CrosswalkError, match="only from events \\['112050'\\]"):
        crosswalk_from_events(EVENTS, REFERENCE - {"112050"}, REFERENCE_DATE)


def test_code_started_twice_without_ending_is_refused():
    broken = EVENTS[~((EVENTS["code"] == "104001") & (EVENTS["event_type"] == "AP"))]
    with pytest.raises(CrosswalkError, match="090001"):
        crosswalk_from_events(broken, REFERENCE, REFERENCE_DATE)


def test_cross_uts_partial_transfers_are_posada_and_budoni():
    crossing = cross_uts_partial_transfers(EVENTS, REFERENCE_DATE)
    assert sorted(crossing["name"]) == ["Budoni", "Posada"]
    assert set(crossing["date"]) == {"2011-02-13"}

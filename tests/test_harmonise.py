"""Property tests for the source-agnostic harmonisation core (SPEC section 9)."""

import pandas as pd
import pytest

from popmap.adapter import join_flags
from popmap.harmonise import HarmoniseError, aggregate, to_reference

LEVELS = ["municipality", "province", "region", "country"]

# Two municipalities A1 and A2 merged into B on 1 January 2021; C never changed.
CROSSWALK = pd.DataFrame(
    {
        "source_code": ["A1", "A2", "B", "C"],
        "valid_from": [None, None, "2021-01-01", None],
        "valid_to": ["2021-01-01", "2021-01-01", None, None],
        "ref_code": ["B", "B", "B", "C"],
        "weight": [1.0, 1.0, 1.0, 1.0],
        "method": ["merge", "merge", "identity", "identity"],
    }
)
UNITS = pd.DataFrame(
    {
        "level": ["municipality", "municipality", "province", "region", "country"],
        "code": ["B", "C", "P", "R", "IT"],
        "name": ["B", "C", "P", "R", "Italia"],
        "name_en": None,
        "name_it": None,
        "parent_code": ["P", "P", "R", "IT", None],
        "nuts2": None,
        "nuts3": None,
    }
)


def observations() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "source_code": ["A1", "A2", "C", "B", "C"],
            "ref_date": ["2020-01-01"] * 3 + ["2021-01-01"] * 2,
            "list_date": ["2019-12-31"] * 3 + ["2021-01-01"] * 2,
            "population": [100, 50, 10, 149, 11],
            "concept": "resident",
            "flags": ["", "", "", "estimate", "estimate"],
            "series": "test",
        }
    )


def test_merged_codes_are_summed_and_totals_are_conserved():
    result = to_reference(observations(), CROSSWALK)
    values = result.set_index(["ref_code", "ref_date"])["population"].to_dict()
    assert values == {
        ("B", "2020-01-01"): 150,
        ("B", "2021-01-01"): 149,
        ("C", "2020-01-01"): 10,
        ("C", "2021-01-01"): 11,
    }


def test_code_not_in_force_on_its_list_date_is_refused():
    wrong = observations()
    wrong.loc[0, "list_date"] = "2021-01-01"  # A1 no longer exists then
    with pytest.raises(HarmoniseError, match="no crosswalk row in force on 2021-01-01"):
        to_reference(wrong, CROSSWALK)


def test_weights_that_do_not_sum_to_one_are_refused():
    doubled = pd.concat([CROSSWALK, CROSSWALK.iloc[[3]]], ignore_index=True)
    with pytest.raises(HarmoniseError, match="Weights do not sum to 1"):
        to_reference(observations(), doubled)


def test_levels_add_up_and_carry_ids_and_flags():
    table = aggregate(to_reference(observations(), CROSSWALK), UNITS, "istat", "2026-01-01", LEVELS)
    for date in ("2020-01-01", "2021-01-01"):
        rows = table[table["ref_date"] == date].groupby("level")["population"].sum()
        assert rows["municipality"] == rows["province"] == rows["region"] == rows["country"]
    country = table[table["level"] == "country"].set_index("year")
    assert country.loc[2021, "unit_id"] == "istat:2026-01-01:country:IT"
    assert list(country["flags"]) == ["", "estimate"]


def test_unit_without_parent_is_refused():
    orphans = UNITS.copy()
    orphans.loc[1, "parent_code"] = "Q"
    with pytest.raises(HarmoniseError, match="no parent"):
        aggregate(to_reference(observations(), CROSSWALK), orphans, "istat", "2026-01-01", LEVELS)


def test_two_series_on_one_date_are_refused():
    mixed = observations()
    mixed.loc[0, "series"] = "other"
    with pytest.raises(HarmoniseError, match="More than one series"):
        to_reference(mixed, CROSSWALK)


def test_two_concepts_on_one_date_are_refused():
    mixed = observations()
    mixed.loc[0, "concept"] = "present"
    with pytest.raises(HarmoniseError, match="More than one concept"):
        to_reference(mixed, CROSSWALK)


def test_parent_has_no_figure_when_a_child_is_missing():
    # C has no figure in 2021: P, R and Italy must have none either, rather than B alone.
    gap = observations().drop(index=4)
    table = aggregate(to_reference(gap, CROSSWALK), UNITS, "istat", "2026-01-01", LEVELS)
    for level in ("province", "region", "country"):
        years = list(table.loc[table["level"] == level, "year"])
        assert years == [2020], level
    assert list(table.loc[table["level"] == "municipality", "year"]) == [2020, 2021, 2020]


def test_unit_created_later_is_zero_before_it_existed_not_missing():
    # D was carved out of C in 2021, so nothing maps onto it in 2020: its people
    # were counted in C. It must show 0 in 2020, and P must keep its 2020 figure.
    crosswalk = pd.concat(
        [
            CROSSWALK,
            pd.DataFrame(
                {
                    "source_code": ["D"],
                    "valid_from": ["2021-01-01"],
                    "valid_to": [None],
                    "ref_code": ["D"],
                    "weight": [1.0],
                    "method": ["identity"],
                }
            ),
        ],
        ignore_index=True,
    )
    units = pd.concat([UNITS, UNITS.iloc[[1]].assign(code="D", name="D")], ignore_index=True)
    later = pd.concat(
        [observations(), observations().iloc[[4]].assign(source_code="D", population=3)],
        ignore_index=True,
    )
    reference = to_reference(later, crosswalk)
    values = reference.set_index(["ref_code", "ref_date"])["population"].to_dict()
    assert values[("D", "2020-01-01")] == 0
    assert values[("D", "2021-01-01")] == 3
    table = aggregate(reference, units, "istat", "2026-01-01", LEVELS)
    province = table[table["level"] == "province"].set_index("year")["population"]
    assert province.to_dict() == {2020: 160, 2021: 163}


def test_join_flags_merges_sorts_and_refuses_unknown_flags():
    assert join_flags(["estimate", "", "break;estimate"]) == "break;estimate"
    assert join_flags([]) == ""
    with pytest.raises(ValueError, match="Unknown flags"):
        join_flags(["guess"])

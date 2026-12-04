"""Property tests for the source-agnostic harmonisation core (SPEC section 9)."""

import pandas as pd
import pytest

from popmap.harmonise import HarmoniseError, aggregate, to_reference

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
            "is_estimate": [False, False, False, True, True],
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
    table = aggregate(to_reference(observations(), CROSSWALK), UNITS, "istat", "2026-01-01")
    for date in ("2020-01-01", "2021-01-01"):
        rows = table[table["ref_date"] == date].groupby("level")["population"].sum()
        assert rows["municipality"] == rows["province"] == rows["region"] == rows["country"]
    country = table[table["level"] == "country"].set_index("year")
    assert country.loc[2021, "unit_id"] == "istat:2026-01-01:country:IT"
    assert list(country["is_estimate"]) == [False, True]


def test_unit_without_parent_is_refused():
    orphans = UNITS.copy()
    orphans.loc[1, "parent_code"] = "Q"
    with pytest.raises(HarmoniseError, match="no parent"):
        aggregate(to_reference(observations(), CROSSWALK), orphans, "istat", "2026-01-01")

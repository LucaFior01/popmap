"""Tests for the Eurostat JSON-stat reader, on a cut-down copy of the real response (4 Dec 2026)."""

import json
from pathlib import Path

import pytest

from popmap.eurostat import EurostatFormatError, parse_jsonstat

FIXTURE = Path(__file__).parent / "fixtures" / "eurostat_demo_r_pjanaggr3_excerpt.json"
EXCERPT = FIXTURE.read_text(encoding="utf-8")


def test_values_are_placed_by_geo_and_year():
    updated, table = parse_jsonstat(EXCERPT)
    assert updated.startswith("2026-11-19")
    values = table.set_index(["geo", "year"])["population"]
    assert values[("ITC11", 2025)] == 2204276  # Torino
    assert values[("ITH59", 2021)] == 337777  # Rimini
    assert len(table) == 12


def test_a_dimension_with_more_than_one_value_is_refused():
    data = json.loads(EXCERPT)
    data["size"][2] = 2  # two sexes: the figures would be ambiguous
    with pytest.raises(EurostatFormatError, match="vary"):
        parse_jsonstat(json.dumps(data))


def test_an_error_page_is_refused():
    with pytest.raises(EurostatFormatError, match="Not a JSON-stat dataset"):
        parse_jsonstat("<html>Service unavailable</html>")

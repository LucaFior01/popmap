"""Tests for the SITUAS readers, on excerpts of the real reports 129 and 61 (4 December 2026)."""

import json
from pathlib import Path

import pytest

from popmap.istat.situas import SituasFormatError, parse_events, parse_municipalities, report_url

FIXTURES = Path(__file__).parent / "fixtures"
EVENTS = (FIXTURES / "situas_129_excerpt.json").read_text(encoding="utf-8")
MUNICIPALITIES = (FIXTURES / "situas_61_excerpt.json").read_text(encoding="utf-8")


def test_report_url_uses_day_month_year():
    assert report_url(129, "2026-01-01") == (
        "https://situas-servizi.istat.it/publish/reportspooljson?pfun=129&pdata=01%2F01%2F2026"
    )


def test_events_have_short_types_iso_dates_and_are_sorted():
    events = parse_events(EVENTS)
    sassari = events[events["code"] == "090064"].iloc[0]
    assert (sassari["event_type"], sassari["date"], sassari["related_code"]) == (
        "RN",
        "2026-01-01",
        "112050",
    )
    assert list(events["date"]) == sorted(events["date"])


def test_unknown_event_type_is_refused():
    rows = json.loads(EVENTS)["resultset"]
    rows[0]["DESC_COD_VARIAZIONE"] = "XX-Something new"
    with pytest.raises(SituasFormatError, match="unknown event types"):
        parse_events(json.dumps({"resultset": rows}))


def test_missing_column_is_refused():
    rows = json.loads(EVENTS)["resultset"]
    for row in rows:
        del row["PRO_COM_T_REL"]
    with pytest.raises(SituasFormatError, match="PRO_COM_T_REL"):
        parse_events(json.dumps({"resultset": rows}))


def test_error_page_instead_of_json_is_refused():
    with pytest.raises(SituasFormatError, match="no JSON resultset"):
        parse_events("<html>Service unavailable</html>")


def test_municipality_list():
    table = parse_municipalities(MUNICIPALITIES)
    assert list(table["code"]) == ["001001", "001002", "001003"]
    assert table["name"].iloc[0] == "Agliè"
    assert table["uts"].iloc[0] == "201"


def test_municipality_listed_twice_is_refused():
    rows = json.loads(MUNICIPALITIES)["resultset"]
    with pytest.raises(SituasFormatError, match="listed twice"):
        parse_municipalities(json.dumps({"resultset": rows + rows[:1]}))

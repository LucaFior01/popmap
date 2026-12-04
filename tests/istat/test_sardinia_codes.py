"""Tests for the Sardinian code file reader, on an excerpt of the real file (4 December 2026)."""

import io
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from popmap.istat.sardinia_codes import (
    SardiniaCodesError,
    check_against_events,
    read_sardinia_zip,
    sardinia_file_url,
)

FIXTURES = Path(__file__).parent / "fixtures"
EXCERPT = (FIXTURES / "sardinia_codes_excerpt.zip").read_bytes()


def events(pairs: list[tuple[str, str]], date: str = "2026-01-01") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "event_type": ["RN"] * len(pairs),
            "date": [date] * len(pairs),
            "code": [old for old, _ in pairs],
            "related_code": [new for _, new in pairs],
        }
    )


REAL_PAIRS = [
    ("090003", "112001"),
    ("090044", "112034"),
    ("090064", "112050"),
    ("111089", "119024"),
    ("092003", "118002"),  # Cagliari's old codes: listed with previous unit 292, not 092
]


def test_link_is_found_on_the_real_page():
    html = (FIXTURES / "codes_page_links.html").read_text(encoding="utf-8")
    assert sardinia_file_url(html) == (
        "https://www.istat.it/wp-content/uploads/2024/09/"
        "Codici-statistici-e-denominazioni-delle-unita-amministrative-della-Sardegna.zip"
    )


def test_reads_date_pairs_and_windows_1252_names():
    effective, pairs = read_sardinia_zip(EXCERPT)
    assert effective == "2026-01-01"
    assert list(zip(pairs["old_code"], pairs["new_code"], strict=True)) == REAL_PAIRS
    assert "Nughedu San Nicolò" in set(pairs["name"])


def test_matching_events_pass():
    effective, pairs = read_sardinia_zip(EXCERPT)
    elsewhere = ("001001", "001999")  # a recode outside Sardinia the same day is not compared
    assert check_against_events(effective, pairs, events([*REAL_PAIRS, elsewhere])) == 5


def test_different_pair_fails():
    effective, pairs = read_sardinia_zip(EXCERPT)
    wrong = [*REAL_PAIRS[:3], ("111089", "119025"), REAL_PAIRS[4]]
    with pytest.raises(SardiniaCodesError, match="only in the file \\[\\('111089', '119024'\\)\\]"):
        check_against_events(effective, pairs, events(wrong))


def test_extra_sardinian_event_in_situas_fails():
    effective, pairs = read_sardinia_zip(EXCERPT)
    with pytest.raises(SardiniaCodesError, match="only in SITUAS \\[\\('090099', '112099'\\)\\]"):
        check_against_events(effective, pairs, events([*REAL_PAIRS, ("090099", "112099")]))


def test_file_without_effective_date_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("x.csv", "Some other title;;\nA;B\n".encode("cp1252"))
    with pytest.raises(SardiniaCodesError, match="In vigore"):
        read_sardinia_zip(buffer.getvalue())

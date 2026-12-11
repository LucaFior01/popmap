from pathlib import Path

import pytest

from popmap.istat.demo_site import (
    BALANCE_PAGE_URL,
    POS_PAGE_URL,
    DiscoveryError,
    balance_municipal_url,
    offered_years,
    posas_municipal_url,
    reconstruction_municipal_url,
    year_page_url,
)

FIXTURES = Path(__file__).parent / "fixtures"


def page(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_offered_years_reads_the_drop_down_oldest_first():
    assert offered_years(page("pos_2026.html")) == list(range(2019, 2027))


def test_offered_years_fails_loudly_when_drop_down_is_missing():
    with pytest.raises(DiscoveryError, match="layout has probably changed"):
        offered_years("<html><body>Maintenance</body></html>")


def test_year_page_url_uses_the_drop_down_parameter_name():
    assert year_page_url(page("pos_2026.html"), 2019) == "https://demo.istat.it/app/?i=POS&a=2019"


def test_posas_url_is_resolved_to_an_absolute_address():
    url = posas_municipal_url(page("pos_2026.html"), POS_PAGE_URL, 2026)
    assert url == "https://demo.istat.it/data/posas/POSAS_2026_it_Comuni.zip"


def test_posas_url_for_an_older_year_page():
    page_url = "https://demo.istat.it/app/?i=POS&a=2019"
    url = posas_municipal_url(page("pos_2019.html"), page_url, 2019)
    assert url == "https://demo.istat.it/data/posas/POSAS_2019_it_Comuni.zip"


def test_posas_url_refuses_a_page_showing_another_year():
    with pytest.raises(DiscoveryError, match="links the file for 2026"):
        posas_municipal_url(page("pos_2026.html"), POS_PAGE_URL, 2025)


def test_posas_url_fails_when_no_municipal_link():
    with pytest.raises(DiscoveryError, match="found 0"):
        posas_municipal_url(page("ric.html"), POS_PAGE_URL, 2026)


def test_reconstruction_url_ignores_the_other_files_on_the_page():
    # The page also links Territorio-Comuni (same data, other layout), provincial and
    # regional files, and PDFs.
    assert reconstruction_municipal_url(page("ric.html")) == (
        "https://demo.istat.it/data/ricostruzione/PopolazioneEta-SingolaArea-Comuni.zip"
    )


def test_balance_page_has_the_same_year_drop_down():
    html = page("p02_2025.html")
    assert offered_years(html, BALANCE_PAGE_URL) == list(range(2019, 2026))
    assert year_page_url(html, 2021, BALANCE_PAGE_URL) == "https://demo.istat.it/app/?i=P02&a=2021"


def test_balance_url_is_the_municipal_file_of_the_year():
    html = page("p02_2025.html")
    url = balance_municipal_url(html, BALANCE_PAGE_URL, 2025)
    assert url == "https://demo.istat.it/data/p2/P2_2025_it_Comuni.zip"
    with pytest.raises(DiscoveryError, match="2024"):
        balance_municipal_url(html, BALANCE_PAGE_URL, 2024)

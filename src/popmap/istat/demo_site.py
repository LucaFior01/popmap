"""Find the population files on ISTAT's demo.istat.it site by reading its pages.

ADR 0002, requirement 1: file addresses are discovered from the links on the
site's pages, never built from a hard-coded pattern, so that a renamed or
moved file is found again, and a page we no longer understand stops the run
with a clear message instead of silently downloading nothing.

Two pages matter (checked 4 December 2026):

- `app/?i=POS`: population on 1 January from 2019 (permanent census). A
  drop-down (`<select id="a0" name="a">`) lists the years on offer; the page
  for one year (`?i=POS&a=<year>`) links that year's all-municipality file,
  whose name ends in `_it_Comuni.zip`.
- `app/?i=RIC`: the 2002-2019 intercensal reconstruction. It links two
  all-municipality files with the same numbers; ADR 0007 picks
  `PopolazioneEta-SingolaArea-Comuni.zip`, one small CSV per municipality.
- `tavole/?t=ricostruzione82`: the 1982-1991 reconstruction (checked
  11 December 2026). It links one zip per province of the time and one,
  `RICOSTRUZIONE_1982_1991_TUTTO.zip`, with all of them (ADR 0016).

A third page (checked 11 December 2026) gives the demographic balance that
separates census and registry corrections from births, deaths and moves
(ADR 0036):

- `app/?i=P02`: the yearly demographic balance from 2019, with the same
  year drop-down as the POS page. The page for one year links that year's
  all-municipality file, whose name ends in `_it_Comuni.zip`.

The functions that read HTML are pure (text in, values out) so they can be
tested on saved copies of the pages.
"""

import re
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin

# Entry pages. These are the site's public addresses, not file locations.
POS_PAGE_URL = "https://demo.istat.it/app/?i=POS"
RIC_PAGE_URL = "https://demo.istat.it/app/?i=RIC"
RIC82_PAGE_URL = "https://demo.istat.it/tavole/?t=ricostruzione82"
BALANCE_PAGE_URL = "https://demo.istat.it/app/?i=P02"

# The id of the year drop-down on the POS page.
YEAR_SELECT_ID = "a0"

POSAS_MUNICIPAL_FILE = re.compile(r"POSAS_(\d{4})_it_Comuni\.zip$")
RECONSTRUCTION_MUNICIPAL_FILE = re.compile(r"PopolazioneEta-SingolaArea-Comuni\.zip$")
RECONSTRUCTION_1982_FILE = re.compile(r"RICOSTRUZIONE_1982_1991_TUTTO\.zip$")
BALANCE_MUNICIPAL_FILE = re.compile(r"P2_(\d{4})_it_Comuni\.zip$")


class DiscoveryError(RuntimeError):
    """A page on demo.istat.it no longer looks the way this module expects."""


class _PageReader(HTMLParser):
    """Collect every link target, and the options of one drop-down, from a page."""

    def __init__(self, select_id: str) -> None:
        super().__init__()
        self.select_id = select_id
        self.links: list[str] = []
        self.select_name: str | None = None
        self.options: list[str] = []
        self._inside_select = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self.links.append(attributes["href"] or "")
        elif tag == "select" and attributes.get("id") == self.select_id:
            self._inside_select = True
            self.select_name = attributes.get("name")
        elif tag == "option" and self._inside_select and attributes.get("value"):
            self.options.append(attributes["value"] or "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "select":
            self._inside_select = False


def _read(html: str) -> _PageReader:
    reader = _PageReader(YEAR_SELECT_ID)
    reader.feed(html)
    reader.close()
    return reader


def links_on_page(html: str) -> list[str]:
    """Return the target of every link (`<a href=...>`) on a page, in page order."""
    return _read(html).links


def offered_years(pos_html: str, page_url: str = POS_PAGE_URL) -> list[int]:
    """Return the years in a page's year drop-down (POS or P02), oldest first."""
    reader = _read(pos_html)
    years = sorted(int(value) for value in reader.options if value.isdigit())
    if not years:
        raise DiscoveryError(
            f"No year drop-down (id '{YEAR_SELECT_ID}') with years found on {page_url}. "
            "The page layout has probably changed; update popmap/istat/demo_site.py."
        )
    return years


def year_page_url(pos_html: str, year: int, page_url: str = POS_PAGE_URL) -> str:
    """Return the address of the POS page (or another page at `page_url`) for `year`.

    The page is a plain HTML form: choosing a year in the drop-down reloads
    the page with the drop-down's name and the chosen year added to the
    address. The parameter name is read from the page, not assumed.
    """
    reader = _read(pos_html)
    if reader.select_name is None:
        raise DiscoveryError(f"The year drop-down on {page_url} has no name attribute.")
    return f"{page_url}&{urlencode({reader.select_name: year})}"


def _single_link(html: str, page_url: str, pattern: re.Pattern[str], what: str) -> str:
    """Return the one link on the page whose address matches `pattern`, as an absolute URL."""
    matches = sorted({link for link in _read(html).links if pattern.search(link)})
    if len(matches) != 1:
        raise DiscoveryError(
            f"Expected exactly one link to {what} on {page_url}, found {len(matches)}: "
            f"{matches}. The page layout has probably changed."
        )
    return urljoin(page_url, matches[0])


def posas_municipal_url(year_html: str, page_url: str, year: int) -> str:
    """Return the URL of the all-municipality POSAS file linked from the page for `year`."""
    url = _single_link(year_html, page_url, POSAS_MUNICIPAL_FILE, "the municipal POSAS file")
    match = POSAS_MUNICIPAL_FILE.search(url)
    linked_year = int(match.group(1)) if match else None
    if linked_year != year:
        raise DiscoveryError(f"The page for {year} links the file for {linked_year}: {url}")
    return url


def reconstruction_municipal_url(ric_html: str) -> str:
    """Return the URL of the all-municipality 2002-2019 reconstruction file (ADR 0007)."""
    return _single_link(
        ric_html, RIC_PAGE_URL, RECONSTRUCTION_MUNICIPAL_FILE, "the municipal reconstruction file"
    )


def reconstruction_1982_url(page_html: str) -> str:
    """Return the URL of the whole-of-Italy 1982-1991 reconstruction file (ADR 0016)."""
    return _single_link(
        page_html, RIC82_PAGE_URL, RECONSTRUCTION_1982_FILE, "the 1982-1991 reconstruction file"
    )


def balance_municipal_url(year_html: str, page_url: str, year: int) -> str:
    """Return the URL of the all-municipality balance file linked from the page for `year`."""
    url = _single_link(year_html, page_url, BALANCE_MUNICIPAL_FILE, "the municipal balance file")
    match = BALANCE_MUNICIPAL_FILE.search(url)
    linked_year = int(match.group(1)) if match else None
    if linked_year != year:
        raise DiscoveryError(f"The page for {year} links the file for {linked_year}: {url}")
    return url

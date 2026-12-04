"""Cross-check the crosswalk against ISTAT's Sardinian code file (ADR 0005).

On 1 January 2026 every one of Sardinia's 377 municipalities got a new code.
Besides recording this in SITUAS, ISTAT published a file pairing each new
code with the previous one, linked from the "Codici dei comuni, delle province
e delle regioni" page on istat.it. ADR 0005 uses it as a cross-check, not a
second source: every pair in the file must be an RN or AP event in SITUAS
on the date the file names, and SITUAS must have no other such event in
Sardinia that day.

The file (checked 4 December 2026) is a zip holding a CSV and an XLSX of the
same table. The CSV is encoded in Windows-1252, uses `;` as separator,
starts with a title line ending "In vigore dal 1° gennaio 2026", and has
column names that run over several lines inside quotes.
"""

import csv
import io
import re
import zipfile
from urllib.parse import urljoin

import pandas as pd

from popmap.istat.demo_site import links_on_page

CODES_PAGE_URL = (
    "https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/"
)
SARDINIA_FILE = re.compile(
    r"Codici-statistici-e-denominazioni-delle-unita-amministrative-della-Sardegna\.zip$"
)
EFFECTIVE = re.compile(r"In vigore dal 1° (gennaio) (\d{4})")
NEW_CODE = "Codice Comune"
OLD_CODE = "Codice Comune precedente"
NAME = "Denominazione Comune"


class SardiniaCodesError(ValueError):
    """The Sardinian code file is missing, unreadable, or disagrees with SITUAS."""


def sardinia_file_url(page_html: str) -> str:
    """The address of the Sardinian code file, read from the codes page."""
    for link in links_on_page(page_html):
        if SARDINIA_FILE.search(link):
            return urljoin(CODES_PAGE_URL, link)
    raise SardiniaCodesError(
        f"No link to the Sardinian code file on {CODES_PAGE_URL}. "
        "The page has probably moved or changed."
    )


def read_sardinia_zip(content: bytes) -> tuple[str, pd.DataFrame]:
    """Return the date the codes took effect (ISO) and the table `old_code`, `new_code`, `name`."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if len(names) != 1:
            raise SardiniaCodesError(f"Expected one CSV in the Sardinian code zip, found {names}")
        text = archive.read(names[0]).decode("cp1252")

    title, body = text.split("\n", 1)
    match = EFFECTIVE.search(title)
    if not match:
        raise SardiniaCodesError(f"No 'In vigore dal 1° gennaio YYYY' in the title: {title!r}")
    effective = f"{match.group(2)}-01-01"

    rows = [row for row in csv.reader(io.StringIO(body), delimiter=";") if any(row)]
    header = [" ".join(column.split()) for column in rows[0]]
    missing = [c for c in (NEW_CODE, OLD_CODE, NAME) if c not in header]
    if missing:
        raise SardiniaCodesError(f"Sardinian code file: missing columns {missing}")
    table = pd.DataFrame(rows[1:], columns=header)
    result = pd.DataFrame(
        {
            "old_code": table[OLD_CODE].str.strip().str.zfill(6),
            "new_code": table[NEW_CODE].str.strip().str.zfill(6),
            "name": table[NAME].str.strip(),
        }
    )
    for column in ("old_code", "new_code"):
        if not result[column].str.fullmatch(r"\d{6}").all():
            raise SardiniaCodesError(f"Sardinian code file: {column} values that are not codes")
    return effective, result


def check_against_events(effective: str, pairs: pd.DataFrame, events: pd.DataFrame) -> int:
    """Check the file's pairs against SITUAS's RN/AP events on `effective`; return the count.

    SITUAS events count as Sardinian when the old code starts with the same
    3 digits as one of the file's old codes (090, 091, 092, 095 and 111 in
    2026), so recodes elsewhere in Italy on the same day do not make the
    check fail. The file's "previous province" column cannot be used for
    this: for the Cagliari codes (092) it holds the metropolitan city's
    unit code, 292.
    """
    day = events[(events["date"] == effective) & events["event_type"].isin(["RN", "AP"])]
    in_file = set(zip(pairs["old_code"], pairs["new_code"], strict=True))
    relevant = day[day["code"].str[:3].isin(set(pairs["old_code"].str[:3]))]
    in_situas = set(zip(relevant["code"], relevant["related_code"], strict=True))
    if in_file != in_situas:
        raise SardiniaCodesError(
            f"Sardinian code file and SITUAS disagree on {effective}: "
            f"only in the file {sorted(in_file - in_situas)[:5]}, "
            f"only in SITUAS {sorted(in_situas - in_file)[:5]}"
        )
    return len(in_file)

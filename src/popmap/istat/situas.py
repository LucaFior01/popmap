"""Read two reports from SITUAS, ISTAT's register of territorial units (ADR 0005).

SITUAS serves each report as JSON from `situas-servizi.istat.it`: the call
names the report (`pfun`) and a date (`pdata`, dd/mm/yyyy), and the answer is
`{"resultset": [ {column: value, ...}, ... ]}`. Checked 4 December 2026.

- **Report 129**, "Variazioni amministrative e territoriali dei comuni dal
  1991": every event that changed a municipality. It ignores `pdata` and
  always returns all events, including some after the reference date, so the
  caller filters by date. Each row links `PRO_COM_T` to `PRO_COM_T_REL`:
  - ES (extinction), RN (renumbering), AP (change of province): old code to
    new code. These are the events that move a population onto another code.
  - CS (creation): the new code to each municipality it came from (the
    reverse of the ES or CECS rows of the same event).
  - CE/AQ (cession/acquisition of part of a territory), CECS (cession that
    forms a new municipality), AQES (absorbing an abolished municipality,
    code unchanged), CD (rename): no code changes.
- **Report 61**, "Elenco dei codici e delle denominazioni delle unità
  territoriali": the municipalities in force on `pdata`.

Both readers check the columns they use, so a change in the reports fails
loudly instead of producing a wrong crosswalk.
"""

import json
from urllib.parse import urlencode

import pandas as pd

SITUAS_URL = "https://situas-servizi.istat.it/publish/reportspooljson"
EVENTS_REPORT = 129
MUNICIPALITIES_REPORT = 61

EVENT_TYPES = {"CS", "ES", "CD", "AQES", "AP", "RN", "CE", "AQ", "CECS"}
MOVES = {"ES", "RN", "AP"}  # events after which a population is found under another code
PARTIAL_TRANSFERS = {"CE", "AQ", "CECS"}

EVENT_COLUMNS = {
    "DESC_COD_VARIAZIONE": "event_type",
    "DATA_INIZIO_AMMINISTRATIVA": "date",
    "PRO_COM_T": "code",
    "COMUNE": "name",
    "COD_UTS": "uts",
    "PRO_COM_T_REL": "related_code",
    "COMUNE_REL": "related_name",
    "COD_UTS_REL": "related_uts",
}
MUNICIPALITY_COLUMNS = {
    "PRO_COM_T": "code",
    "COMUNE": "name",
    "COD_UTS": "uts",
    "COD_REG": "region",
    "COM_NUTS2_2024": "nuts2",  # the NUTS version is in the column name: a new one fails loudly
    "COM_NUTS3_2024": "nuts3",
}
NUTS_VERSION = "2024"


class SituasFormatError(ValueError):
    """A SITUAS report does not look as this module expects."""


def report_url(report: int, date: str) -> str:
    """The address of a report's JSON for `date` (ISO, for example "2026-01-01")."""
    year, month, day = date.split("-")
    return f"{SITUAS_URL}?{urlencode({'pfun': report, 'pdata': f'{day}/{month}/{year}'})}"


def _rows(text: str, report: int, columns: dict[str, str]) -> pd.DataFrame:
    """The `resultset` of a report as a table, with `columns` checked and renamed."""
    try:
        rows = json.loads(text)["resultset"]
    except (ValueError, KeyError, TypeError) as error:
        raise SituasFormatError(f"SITUAS report {report}: no JSON resultset ({error})") from error
    if not rows:
        raise SituasFormatError(f"SITUAS report {report} is empty.")
    table = pd.DataFrame(rows)
    missing = sorted(set(columns) - set(table.columns))
    if missing:
        raise SituasFormatError(f"SITUAS report {report}: missing columns {missing}")
    table = table[list(columns)].rename(columns=columns).astype(str)
    for column in ("code", "related_code"):
        if column in table and not table[column].str.fullmatch(r"\d{6}").all():
            bad = list(table.loc[~table[column].str.fullmatch(r"\d{6}"), column])[:5]
            raise SituasFormatError(f"SITUAS report {report}: {column} not 6 digits: {bad}")
    return table


def parse_events(text: str) -> pd.DataFrame:
    """Read report 129 into a table sorted by date.

    Columns: `event_type` (for example "ES"), `date` (ISO "YYYY-MM-DD"),
    `code`, `name`, `uts`, `related_code`, `related_name`, `related_uts`.
    """
    events = _rows(text, EVENTS_REPORT, EVENT_COLUMNS)
    events["event_type"] = events["event_type"].str.split("-").str[0]
    unknown = sorted(set(events["event_type"]) - EVENT_TYPES)
    if unknown:
        raise SituasFormatError(f"SITUAS report 129: unknown event types {unknown}")
    if not events["date"].str.match(r"\d{4}-\d{2}-\d{2}T").all():
        raise SituasFormatError("SITUAS report 129: dates are not ISO timestamps")
    events["date"] = events["date"].str[:10]
    return events.sort_values(["date", "event_type", "code"], ignore_index=True)


def parse_municipalities(text: str) -> pd.DataFrame:
    """Read report 61 into a table sorted by code.

    Columns: `code`, `name`, `uts`, `region`, `nuts2`, `nuts3` (NUTS 2024).
    """
    table = _rows(text, MUNICIPALITIES_REPORT, MUNICIPALITY_COLUMNS)
    duplicated = table.loc[table["code"].duplicated(), "code"]
    if len(duplicated):
        raise SituasFormatError(f"SITUAS report 61: codes listed twice: {list(duplicated)[:5]}")
    return table.sort_values("code", ignore_index=True)

"""Cross-check the bulk files against ISTAT's SDMX database, for one municipality (ADR 0008).

The bulk files (ADR 0002) are the data source. This check asks ISTAT's SDMX
service, which serves the same database through a different route, for
Roma's whole series in both dataflows (two requests) and compares every
year with the bulk files, including the "estimate" flag of the latest year.

The service is slow and sometimes does not answer at all, so (ADR 0008):

- a timeout or server error *skips* the check and says why; the run goes on;
- HTTP 429 stops the run like any other rate-limit refusal (SPEC section 7);
- a *mismatch*, when SDMX does answer, fails the run: two routes to the same
  database must agree exactly.

Responses are requested as SDMX-CSV, which ISTAT honours (checked 4
December 2026): one header line, then one line per observation, with the
value in `OBS_VALUE` and the flag (for example `e`, estimate) in
`OBS_STATUS`.
"""

import csv
import io
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlencode

import pandas as pd

from popmap.http import RateLimitedError, SourceUnavailableError, ThrottledClient

SDMX_DATA_URL = "https://esploradati.istat.it/SDMXWS/rest/data"
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
CHECK_MUNICIPALITY = "058091"  # Roma: large, and its code has not changed since 2002

# Dataflow IDs and series keys from ADR 0002. AGE and SEX are in a different
# order in the two dataflows, so each key is written out in full.
POSAS_FLOW = "22_289_DF_DCIS_POPRES1_24"  # FREQ.REF_AREA.DATA_TYPE.SEX.AGE.MARITAL_STATUS
RECONSTRUCTION_FLOW = (
    "164_164_DF_DCIS_RICPOPRES2011_24"  # FREQ.REF_AREA.DATA_TYPE.AGE.SEX.CITIZENSHIP
)


def posas_key(code: str) -> str:
    """Series key for total resident population on 1 January in the POPRES1 dataflow."""
    return f"A.{code}.JAN.9.TOTAL.99"


def reconstruction_key(code: str) -> str:
    """Series key for total resident population on 1 January in the reconstruction dataflow."""
    return f"A.{code}.JAN.TOTAL.9.TOTAL"


@dataclass(frozen=True)
class Observation:
    """One year's value from SDMX, with its status flag ("" when none)."""

    value: int
    status: str


@dataclass(frozen=True)
class Comparison:
    """SDMX and the bulk file side by side for one dataflow and year."""

    dataflow: str
    year: int
    sdmx: int | None
    bulk: int | None
    sdmx_estimate: bool | None
    bulk_estimate: bool | None

    @property
    def matches(self) -> bool:
        """True when both routes give the same value and the same estimate flag."""
        same_flag = self.bulk_estimate is None or self.sdmx_estimate == self.bulk_estimate
        return self.sdmx is not None and self.sdmx == self.bulk and same_flag


@dataclass
class CrossCheckReport:
    """The outcome of the cross-check, for the run log and the pull request."""

    municipality: str
    status: Literal["ok", "mismatch", "skipped"] = "ok"
    skipped_reason: str | None = None
    comparisons: list[Comparison] = field(default_factory=list)

    def summary(self) -> str:
        """A short text for the run log."""
        if self.status == "skipped":
            return f"SDMX cross-check skipped: {self.skipped_reason}"
        wrong = [c for c in self.comparisons if not c.matches]
        if not wrong:
            return (
                f"SDMX cross-check ok: {len(self.comparisons)} values for municipality "
                f"{self.municipality} match the bulk files."
            )
        lines = [f"SDMX cross-check FAILED for municipality {self.municipality}:"]
        lines += [
            f"  {c.dataflow} {c.year}: SDMX {c.sdmx} (estimate {c.sdmx_estimate}), "
            f"bulk {c.bulk} (estimate {c.bulk_estimate})"
            for c in wrong
        ]
        return "\n".join(lines)


class CrossCheckMismatchError(ValueError):
    """SDMX answered and disagrees with the bulk files; the message is the report."""


def data_url(dataflow: str, key: str, first_year: int, last_year: int) -> str:
    """The SDMX REST address for one series over a range of years."""
    query = urlencode({"startPeriod": first_year, "endPeriod": last_year})
    return f"{SDMX_DATA_URL}/{dataflow}/{key}?{query}"


def parse_sdmx_csv(text: str) -> dict[int, Observation]:
    """Read an SDMX-CSV response for one series into {year: observation}."""
    rows = list(csv.DictReader(io.StringIO(text)))
    result: dict[int, Observation] = {}
    for row in rows:
        year = int(row["TIME_PERIOD"])
        if year in result:
            raise ValueError(f"SDMX response has two observations for {year}; is the key complete?")
        result[year] = Observation(value=int(row["OBS_VALUE"]), status=row.get("OBS_STATUS") or "")
    return result


def compare(
    dataflow: str,
    sdmx: dict[int, Observation],
    bulk: pd.DataFrame,
    code: str,
) -> list[Comparison]:
    """Compare SDMX observations with the bulk table's rows for `code`, year by year.

    `bulk` has `municipality_code`, `year`, `population` and optionally
    `is_estimate`. Every year present in either source is compared, so a
    year missing on one side shows up as a mismatch.
    """
    rows = bulk[bulk["municipality_code"] == code]
    values = {int(y): int(v) for y, v in zip(rows["year"], rows["population"], strict=True)}
    flags: dict[int, bool] = {}
    if "is_estimate" in rows.columns:
        flags = {int(y): bool(f) for y, f in zip(rows["year"], rows["is_estimate"], strict=True)}
    comparisons = []
    for year in sorted(set(sdmx) | set(values)):
        observation = sdmx.get(year)
        comparisons.append(
            Comparison(
                dataflow=dataflow,
                year=year,
                sdmx=observation.value if observation else None,
                bulk=values.get(year),
                sdmx_estimate=(observation.status == "e") if observation else None,
                bulk_estimate=flags.get(year),
            )
        )
    return comparisons


def cross_check(
    client: ThrottledClient,
    posas: pd.DataFrame,
    reconstruction: pd.DataFrame,
    code: str = CHECK_MUNICIPALITY,
) -> CrossCheckReport:
    """Run the cross-check and return its report.

    Raises `RateLimitedError` on HTTP 429 and `CrossCheckMismatchError` on
    a disagreement. A timeout or server error returns a "skipped" report.
    """
    report = CrossCheckReport(municipality=code)
    queries = [
        (POSAS_FLOW, posas_key(code), posas),
        (RECONSTRUCTION_FLOW, reconstruction_key(code), reconstruction),
    ]
    for dataflow, key, bulk in queries:
        url = data_url(dataflow, key, int(bulk["year"].min()), int(bulk["year"].max()))
        try:
            # One attempt only: a retry after a 5-minute timeout doubles the wait and the load.
            response = client.get(url, headers={"Accept": SDMX_CSV}, max_attempts=1)
        except RateLimitedError:
            raise
        except SourceUnavailableError as error:
            report.status = "skipped"
            report.skipped_reason = str(error)
            return report
        report.comparisons += compare(dataflow, parse_sdmx_csv(response.text), bulk, code)

    if not all(comparison.matches for comparison in report.comparisons):
        report.status = "mismatch"
        raise CrossCheckMismatchError(report.summary())
    return report

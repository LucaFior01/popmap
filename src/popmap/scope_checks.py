"""Checks shared by the World and Europe scopes, and the report every scope writes.

The Italy scope has its own, longer list in `validate.py`; the report format
is the same, so `export.py` reads any scope's report the same way.
"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandas as pd

from popmap.export import REPORT, VALIDATION_DOWNLOADS
from popmap.validate import CheckResult, ValidationError, json_records


def levels_add_up(table: pd.DataFrame, units: pd.DataFrame, levels: list[str]) -> CheckResult:
    """Every unit with a figure equals the sum of its children, every year (SPEC section 9)."""
    parents = units.set_index(["level", "code"])["parent_code"]
    problems: list[dict[str, Any]] = []
    for child, parent in zip(levels, levels[1:], strict=False):
        rows = table[table["level"] == child]
        sums = rows.groupby([rows["code"].map(parents.loc[child]), "year"])["population"].sum()
        actual = table[table["level"] == parent].set_index(["code", "year"])["population"]
        joined = pd.concat({"children": sums, "unit": actual}, axis=1, join="inner")
        wrong = joined[joined["children"] != joined["unit"]].rename_axis(["code", "year"])
        problems += json_records(wrong.reset_index().assign(level=parent).head(50))
    return CheckResult(
        "hierarchy",
        not problems,
        f"{len(problems)} unit-years where children do not add up",
        problems[:50],
    )


def compare_totals(
    name: str, ours: pd.Series, theirs: pd.Series, tolerance: float, what: str
) -> CheckResult:
    """Two series indexed alike (by year, or unit and year) agree within a relative tolerance.

    Only index entries present in both are compared; the summary says how many.
    """
    both = pd.concat({"ours": ours, "theirs": theirs}, axis=1, join="inner")
    both["relative_difference"] = (both["ours"] - both["theirs"]).abs() / both["theirs"]
    wrong = both[both["relative_difference"] > tolerance]
    details = json_records(wrong.reset_index().head(50))
    return CheckResult(
        name,
        wrong.empty,
        f"{len(wrong)} of {len(both)} {what} differ by more than {tolerance:.3%}",
        details,
    )


def write_report(
    interim_dir: Path,
    checks: list[CheckResult],
    extra: dict[str, Any],
    sources: list[dict[str, str]],
    downloads: list[dict[str, object]],
) -> dict[str, Any]:
    """Write the report and the validation downloads; raise `ValidationError` if a check failed."""
    passed = all(check.passed for check in checks)
    report = {
        **extra,
        "checks": [asdict(check) for check in checks],
        "passed": passed,
        "sources": sources,
    }
    interim_dir.mkdir(parents=True, exist_ok=True)
    (interim_dir / REPORT).write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )
    (interim_dir / VALIDATION_DOWNLOADS).write_text(
        json.dumps(downloads, indent=2) + "\n", encoding="utf-8"
    )
    if not passed:
        summary = "\n".join(
            f"  {'ok  ' if c.passed else 'FAIL'} {c.name}: {c.summary}" for c in checks
        )
        raise ValidationError(f"Validation failed; details in {interim_dir / REPORT}:\n{summary}")
    return report

"""Eurostat's NUTS 3 population, used only to validate the ISTAT figures (ADR 0003).

One request to Eurostat's dissemination API returns `demo_r_pjanaggr3`
(population on 1 January, total, both sexes) for every NUTS 3 region in
Europe as JSON-stat 2.0, about 0.7 MB. Checked 4 December 2026.

In JSON-stat, `value` is a dictionary from a position in the flattened
cube to a number: the position is computed from each dimension's index
and the sizes of the dimensions after it, like a row-major array.
"""

import json

import pandas as pd

DATA_URL = (
    "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_r_pjanaggr3"
    "?format=JSON&lang=EN&sex=T&age=TOTAL&geoLevel=nuts3"
)


class EurostatFormatError(ValueError):
    """The Eurostat response does not look as this module expects."""


def parse_jsonstat(text: str) -> tuple[str, pd.DataFrame]:
    """Return the dataset's `updated` timestamp and a table `geo`, `year`, `population`, `status`.

    Every dimension other than `geo` and `time` must have a single value,
    as the query filters them; otherwise the figures would be ambiguous.
    """
    try:
        data = json.loads(text)
        ids: list[str] = data["id"]
        sizes: list[int] = data["size"]
        dimensions = data["dimension"]
        values: dict[str, float] = data["value"]
    except (ValueError, KeyError, TypeError) as error:
        raise EurostatFormatError(f"Not a JSON-stat dataset: {error}") from error
    if "geo" not in ids or "time" not in ids:
        raise EurostatFormatError(f"Expected geo and time dimensions, got {ids}")
    extra = {
        name: size for name, size in zip(ids, sizes, strict=True) if name not in ("geo", "time")
    }
    if any(size != 1 for size in extra.values()):
        raise EurostatFormatError(f"Dimensions other than geo and time vary: {extra}")

    labels = {}
    for name in ("geo", "time"):
        index = dimensions[name]["category"]["index"]
        labels[name] = {position: code for code, position in index.items()}
    stride = {name: 1 for name in ids}
    for position in range(len(ids) - 2, -1, -1):
        stride[ids[position]] = stride[ids[position + 1]] * sizes[position + 1]
    time_size = sizes[ids.index("time")]
    status = data.get("status", {})

    rows = []
    for key, value in values.items():
        flat = int(key)
        geo = labels["geo"][(flat // stride["geo"]) % sizes[ids.index("geo")]]
        year = labels["time"][(flat // stride["time"]) % time_size]
        rows.append((geo, int(year), int(value), status.get(key, "")))
    table = pd.DataFrame(rows, columns=["geo", "year", "population", "status"])
    return str(data.get("updated", "")), table.sort_values(["geo", "year"], ignore_index=True)

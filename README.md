# popmap

An interactive, bilingual (English and Italian) map of how resident population changed in Italy's regions and provinces since 2002, as a choropleth and as a cartogram.

Work in progress. The specification is in [SPEC.md](SPEC.md), the design decisions in [docs/decisions/](docs/decisions/), and a suggested reading order of the code in [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md).

## Development

Requires [uv](https://docs.astral.sh/uv/).

```
uv sync                 # install Python and the dependencies
uv run pytest           # tests (offline; add `-m network` for the ones that call ISTAT)
uv run ruff check .     # lint
uv run mypy             # type check
```

Data sources, licences, the full build command and known limitations will be documented here as the pipeline is completed.

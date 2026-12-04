# 0008. SDMX cross-check: plain httpx, and a timeout skips the check instead of failing the run

Status: Accepted (4 December 2026), as proposed.

## Context

SPEC section 3 asks for an evaluation of the `sdmx1` package against ISTAT's SDMX endpoint, with an ADR either way. Since ADR 0002, SDMX is only a cross-check: two or three single-municipality queries per run, compared with the bulk files (SPEC sections 5.1 and 7).

Tried on 4 December 2026, about 01:00 CET, one query each, the second 30 seconds after the first gave up:

| Route | Query | Result |
|---|---|---|
| `sdmx1` 2.28.0, built-in source `ISTAT` (`https://esploradati.istat.it/SDMXWS/rest`) | `22_289_DF_DCIS_POPRES1_24`, key `A.058091.JAN.9.TOTAL.99`, 2025 | Read timeout after 300 s |
| Plain HTTP (`curl`), same URL, `Accept: application/vnd.sdmx.data+csv;version=1.0.0` | same | No byte received in 400 s |

On 3 December the same kind of query answered in 17–97 seconds (0002). So the timeouts come from the service, not from either client, and the comparison between the two clients is inconclusive. Whether ISTAT honours the CSV `Accept` header is also unverified.

What is already known about the service: the all-municipality request never answers (0002), and now even single-municipality requests can hang for more than 5 minutes.

The bulk files already cross-check each other well. On the first full run, the 2019 national total of the reconstruction equals the POSAS 2019 total (59,816,673), and the POSAS 2025 national total equals the Eurostat total for Italy (58,943,464, ADR 0003). The validate step will make both checks per unit.

## Options considered

Client:

1. **`sdmx1`.** Understands SDMX-ML structure messages and knows ISTAT's address. Adds `lxml` and about a dozen other packages. Its strengths (structure parsing, code lists) are not needed to read one number per query with a fixed key.
2. **Plain `httpx`**, through the existing `ThrottledClient`, reading the SDMX-ML or CSV response with a short, tested parser. No new dependency, and the same throttle, retry and 429 rules as every other ISTAT request.

What a run does when SDMX does not answer:

- **A. Fail the run.** Strict, but with the service in this state many monthly runs would fail for a reason unrelated to the data.
- **B. Skip the check, and say so.** A timeout or server error is reported as "SDMX cross-check skipped: <reason>" in the run log and the pull request summary, and the run continues. A 429 still stops all further ISTAT requests in that run (SPEC section 7). A *mismatch*, when SDMX does answer, fails the run like any other validation failure.

## Choice

**Option 2 with policy B.**

- The cross-check runs last in `fetch_population`, after all bulk files are safely downloaded, so a hung SDMX request cannot cost the bulk data.
- It queries Roma (058091) for the latest POSAS year and for 2019 in both dataflows, with a timeout of 300 seconds per request and no retries on timeout (a retry would double the wait and the load).
- The query keys are built per dataflow, because the order of AGE and SEX differs between the two DSDs (0002).
- The parser is tested on a saved real response as soon as the service answers again. Until one has been captured, the format choice (SDMX-ML or CSV) stays open.

## Consequences

- A run can complete without its SDMX cross-check. The run report must make this visible, so that a long series of skipped checks is noticed.
- `sdmx1` is not a dependency. If later work needs structure queries (code lists for the 1861 extension, for example), revisit.
- The step-1 code is otherwise complete. This check is added once a real response has been captured.

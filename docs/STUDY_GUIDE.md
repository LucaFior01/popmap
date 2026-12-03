# Study guide

A suggested order for reading the code, from data in to pixels out. One paragraph per module. Read SPEC.md and the accepted ADRs in `docs/decisions/` first: they explain why the code is shaped the way it is.

This guide grows with the code. Modules not yet written are not listed.

## 1. Getting files from the internet

**`http.py`.** Every request to ISTAT goes through `ThrottledClient.get`. It waits so that requests are at least 15 seconds apart, retries a server error up to four times with pauses of 30, 60 and 120 seconds, and gives up straight away on HTTP 429 ("too many requests"), because retrying that is what gets an IP blocked for days. The tests replace the network and the clock with fakes, so they check the waiting without waiting.

**`raw_cache.py`.** Every downloaded file is saved in `data/raw/` under its SHA-256 checksum, a 64-character fingerprint of its content. Two downloads with identical content share one file; a revised file gets a new name even if ISTAT kept the old one. `DownloadRecord` is the line the manifest keeps for each file: URL, time retrieved, size and checksum (ADR 0002).

## 2. Finding ISTAT's population files

**`istat/demo_site.py`.** ISTAT publishes the population files on demo.istat.it, linked from two ordinary web pages. This module reads those pages like a browser would: it lists the years in the POS page's drop-down, opens the page for each year, and picks out the one link ending in `_it_Comuni.zip`. From the RIC page it picks the 2002–2018 reconstruction file. If a page stops looking as expected (no drop-down, no link, two candidate links) it raises `DiscoveryError` with a message saying so, rather than guessing. The tests run on trimmed copies of the real pages, saved in `tests/istat/fixtures/`.

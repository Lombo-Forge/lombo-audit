---
name: adapt
description: Change LomboAudit's checks, thresholds, settings or report without breaking it. Use when the user wants a different rule, a new check, a new setting, a new service call or a different alert target.
---

# Adapt LomboAudit

1. **Change a threshold:** the bitrate floors (`LOW_MBPS`), the shortest runtime judged (`MIN_RUNTIME_MIN`) and the
   rows per list (`SHOW`) are at the top of `core.py`; the show cap (`SERIES_CAP`) is in `audit.py`. Keep them
   conservative: a short accurate list beats a long one nobody reads. Update the numbers in `docs/how-it-works.md`.
2. **Change or add a check:** write the test first in `tests/test_core.py` with plain data, then a pure function in
   `core.py`. A new list needs a key in `LISTS` and a call in `audit.py` inside the `try` of the service it reads, so a
   failure drops only that check.
3. **Add a setting:** validate it in `config.py` (the error names the variable), add it to `SETTINGS`, add a commented
   line to `.env.example` (a test keeps them in step), and test a bad value in `tests/test_app.py`.
4. **Add a service call:** a GET method in `clients.py`, the route in the fakes in `tests/conftest.py`, a test. Check it
   against a throwaway instance of the service first. The app never writes to a service: do not add PUT, DELETE or
   command calls.
5. **The transcode section** reads the Playback Reporting plugin's `PlaybackActivity` table with one fixed `SELECT`
   (`PLAYBACK_QUERY` in `clients.py`). The endpoint runs any SQL it is given, so never put user input in it.
6. **Change alerts:** `notify.py` posts JSON (`content` and `text`) in parts under 1900 characters.
7. **Run:** `pre-commit run --all-files` and `pytest -q --cov`. Both must pass. `plan` must stay read-only and
   `DRY_RUN` must default to true.

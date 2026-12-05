# How it is built

## Contents

- [The shape](#the-shape)
- [Contracts](#contracts)
- [The report](#the-report)
- [What each command prints](#what-each-command-prints)
- [Settings](#settings)
- [Safe by default](#safe-by-default)
- [Adding a check](#adding-a-check)

## The shape

```
Jellyfin (items, Playback Reporting) --\
Sonarr (optional) ----------------------+-- clients.py (on http.py) --> audit.py --> core.py (judges, renders)
Radarr, one or more (optional) --------/                                   |
                                                                             v
                                         cli.py --> notify.py --> your webhook
                                            \----> state.py (one timestamp file, for --loop)
```

## Contracts

| Module | Gets | Returns | Touches |
|---|---|---|---|
| `core.py` | plain dicts as Sonarr, Radarr, Jellyfin and the Playback Reporting plugin return them, a `Language` | lists of finding rows `{"title", "detail"}`, the shaped report dict, the report text | nothing: no network, disk or clock |
| `http.py` | method, path, params, body | parsed JSON, or `ApiError("<service> <path>: <reason>")` with `.status` (HTTP code or `None`) | network |
| `clients.py` | settings | `Jellyfin`, `Arr` (Sonarr/Radarr API v3) | network, **GET only**, plus the plugin's read-only query (a `SELECT` sent by POST) |
| `audit.py` | clients, `Language`, the date the transcode window starts | the report dict (below) | network, read-only; never raises for a service that fails, it lists it under `errors` |
| `state.py` | a path | the time of the last finished round, or `None` | one small text file |
| `notify.py` | url, text | nothing, or `NotifyError` | webhook POSTs (the text split into parts under 1900 characters) |
| `cli.py` | argv, environment | exit code | the only place that prints and reads the clock |

### core.py

- `Language(name, tokens)`: `name` is what the report says ("English"), `tokens` every spelling Sonarr and Radarr use (`english`, `eng`, `en`).
- `movie_findings(movies, lang, tag="") -> {"no_language", "low_bitrate", "probe_failed": [rows]}`: one Radarr `/api/v3/movie` list.
- `series_files_findings(series, files, lang) -> same keys`: one Sonarr series and its `/api/v3/episodefile` list, one line per check.
- `queued_seasons(queue) -> {(series id, season)}` and `missing_episodes(series, downloading) -> [rows]`.
- `duplicates(items) -> [rows]`: Jellyfin `Movie`/`Series` items sharing a TMDB or TVDB id. A copy with `4k` or `2160p` in its path is grouped apart.
- `shape(lists) -> {key: {"total": n, "rows": first 25}}`.
- `transcode_report(rows, days) -> dict`: rows are `{"user", "client", "device", "method", "seconds"}` from the plugin.
- `render(report, lang) -> str`: the text printed and sent.

## The report

```python
{
    "checked_at": "2026-12-04 10:00 UTC",  # set by cli.py
    "missing": {"total": 3, "rows": [{"title": "Example Show", "detail": "Missing episodes: S02 6/10"}]},
    "duplicates": {...},
    "no_language": {...},
    "low_bitrate": {...},
    "probe_failed": {...},
    "transcodes": None or {"days", "hours", "transcode_hours", "stream_hours", "pct", "kinds", "clients", "people"},
    "notes": ["Transcodes skipped: the Playback Reporting plugin is not installed in Jellyfin."],
    "errors": ["Radarr 4K did not answer (HTTP 503)"],  # at most 12
}
```

A check whose service is not set up, or did not answer, has `None` instead of a list, so the report can say
"not checked" rather than "none found".

## What each command prints

- `doctor`: one `[ ok ]`, `[WARN]` or `[FAIL]` line each for the settings, Jellyfin (reachable, key accepted), the
  Playback Reporting plugin (a `WARN` when missing: only the transcode section is skipped), Sonarr and every Radarr
  (version), the webhook and the mode. Exit code 1 when any line is `FAIL`.
- `plan`: the report text. Never sends, never writes the state file. Exit 0, also when a service failed (it is in the report).
- `run`: the report text, then sends it to the webhook when `DRY_RUN=false` and a webhook is set. Exit 1 only when the
  webhook fails.
- `run --loop`: a round when the last finished round is older than `INTERVAL_SECONDS` (one week by default), checked
  every hour, so a restart does not send the report again. The time is kept in `STATE_FILE`. With `RUN_NOW_FILE`
  set it checks every minute instead, and a file at that path starts a round at once (the file is removed first).
- `run` with `REPORT_FILE` set also writes the report dict above as JSON (temporary name, then rename), with
  `checked_ts` (Unix seconds) added; in dry run too. A file it cannot write is a warning, never a failed round.
- A bad setting: one `[FAIL] settings: ...` line on stderr naming the variable, exit 2.

## Settings

Every setting is an environment variable with the `LOMBO_AUDIT_` prefix, validated in `config.py`; `SETTINGS` lists
them and a test keeps `.env.example` in step.

| Setting | Default | |
|---|---|---|
| `JELLYFIN_URL`, `JELLYFIN_API_KEY` | required | |
| `SONARR_URL`, `SONARR_API_KEY` | empty (off) | missing episodes and the per-episode checks |
| `RADARR_URLS`, `RADARR_API_KEYS` | empty (off) | comma lists in the same order, one entry per Radarr |
| `RADARR_NAMES` | `Radarr`, `Radarr 2`, ... | comma list; shown beside movie titles when there is more than one |
| `LANGUAGE` | `English,eng,en` | the first entry is the name shown; all are spellings that count |
| `TRANSCODE_DAYS` | `30` | 1 to 365 |
| `WEBHOOK_URL` | empty | |
| `DRY_RUN` | `true` | `run` sends nothing while true |
| `INTERVAL_SECONDS` | `604800` | at least 3600 |
| `STATE_FILE` | `/data/last-run` | |
| `REPORT_FILE` | empty (off) | JSON copy of each `run`'s report |
| `RUN_NOW_FILE` | empty (off) | `run --loop` runs a round within a minute when this file appears |

Thresholds (bitrate floors, the 20-minute shortest runtime, the 500-show cap) are constants at the top of `core.py`
and `audit.py`, deliberately conservative: a short accurate list beats a long one nobody reads.

## Safe by default

- It never writes to any service: the clients have no PUT, DELETE or command calls. The only POST is the plugin's
  query, a fixed `SELECT` whose one variable part is a date the app makes itself.
- `plan` never sends or writes anything. `DRY_RUN` is true until set to false.
- A service that fails drops only its own checks; the rest of the report still goes out.
- Unknown audio languages (`und`, empty) are never judged; a file Sonarr/Radarr could not read is listed once under
  "probe failed" and not judged further.

## Adding a check

Write a pure function in `core.py` with a test in `tests/test_core.py`, a key in `LISTS` (its heading), and call it
from `audit.py` inside the `try` of the service it reads.

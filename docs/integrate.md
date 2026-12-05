# Build LomboAudit into your own dashboard

The basic install ([README](../README.md#install-in-a-minute)) is enough for a weekly report in Discord. This page is
for more: a card in your own admin page that shows the last report, and a "Check now" button. It is written so a
person or a coding agent can follow it step by step and fit it to an existing project.

LomboAudit stays the only thing that reads Sonarr, Radarr and Jellyfin. Your dashboard only reads one JSON file and
makes one empty file, so none of the checks have to live in your code.

## Contents

- [What you can connect](#what-you-can-connect)
- [Set up](#set-up)
- [Show the last report](#show-the-last-report)
- [A "Check now" button](#a-check-now-button)
- [Check that it works](#check-that-it-works)
- [How the author's server does it](#how-the-authors-server-does-it)

## What you can connect

| Your piece | Reads or writes | Turned on by |
|---|---|---|
| A card with the last report | reads `REPORT_FILE` (JSON) | `LOMBO_AUDIT_REPORT_FILE` |
| A "Check now" button | makes an empty file at `RUN_NOW_FILE` | `LOMBO_AUDIT_RUN_NOW_FILE` and `run --loop` |

Both are files, so your dashboard needs no network access to LomboAudit, no token and no API key.

## Set up

1. Run LomboAudit as `run --loop` (the default command in `compose.example.yaml`).
2. Set both files inside its data folder:
   ```sh
   LOMBO_AUDIT_REPORT_FILE=/data/report.json
   LOMBO_AUDIT_RUN_NOW_FILE=/data/run-now
   ```
3. Mount the same folder into your dashboard's container. Mount it writable only if you want the button; read-only
   is enough for the card:
   ```yaml
   services:
     my-dashboard:
       volumes:
         - ./lombo-audit-data:/audit        # the folder LomboAudit has as /data
   ```
4. Restart LomboAudit, then run `lombo-audit run` once (in dry run nothing is sent), so the report file exists.

## Show the last report

The file is the report in [architecture.md](architecture.md#the-report) plus `checked_ts` (Unix seconds). It is
written to a temporary name and renamed, so a reader never sees half a file. In dry run it is written too.

Rules for your reader:

- Each list (`missing`, `duplicates`, `no_language`, `low_bitrate`, `probe_failed`) is `{"total", "rows"}`, with at
  most 25 rows of `{"title", "detail"}`. Show `total`, not the row count.
- A list that is `null` was **not checked** (its service is not set up or did not answer). Show "not checked", never
  "none found".
- `errors` (at most 12 strings) says what did not answer. Show them.
- A missing or damaged file means "not checked yet". Catch the error; never fail your page over it.
- Ignore keys you do not know: new ones can be added in 1.x.

A reader in Python, the whole of it:

```python
import json

LISTS = ("missing", "duplicates", "no_language", "low_bitrate", "probe_failed")


def last_report(path="/audit/report.json"):
    try:
        with open(path, encoding="utf-8") as f:
            rep = json.load(f)
        out = {"checked_ts": float(rep["checked_ts"]), "errors": [str(e) for e in rep.get("errors") or []]}
        for name in LISTS:
            if isinstance(rep.get(name), dict):  # None: that check did not run
                out[name] = {"total": int(rep[name]["total"]), "rows": rep[name]["rows"]}
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return {"checked_ts": None}  # not checked yet
```

## A "Check now" button

1. Make an empty file at the run-now path (in your dashboard: `/audit/run-now`).
2. LomboAudit notices it within a minute, removes it, and runs a round. With `DRY_RUN=false` and a webhook, **that
   round also posts the report**, like the weekly one.
3. Poll the report file every few seconds until `checked_ts` changes. A round takes from a few seconds to a few
   minutes on a large library; give up after about 3 minutes and tell the person to reload later.
4. Refuse a second press within a few minutes of the last `checked_ts`. A round reads every title, so it should not
   run on every click.

If making the file fails, LomboAudit's folder is not mounted writable, or its container is not running. Say that.

## Check that it works

1. `docker compose exec lombo-audit lombo-audit doctor`: every line `ok`.
2. `cat <data folder>/report.json`: it has `checked_ts`.
3. `touch <data folder>/run-now`, wait a minute: the file is gone and `checked_ts` is newer.
4. Open your card: the totals match `lombo-audit plan`.

## How the author's server does it

The author's server has a small Python web panel (FastAPI) next to the apps:

- LomboAudit runs with `DRY_RUN`, `REPORT_FILE=/data/report.json` and `RUN_NOW_FILE=/data/run-now`; its data folder
  is mounted into the panel as `/audit`, writable.
- The panel's Library tab has one card built from the reader above: one line per list with its total, the first rows
  behind a "show" link, "not checked" for a `null` list, and the time of the last check.
- "Check now" is one POST route that refuses a press within 5 minutes of the last check, makes `/audit/run-now`, then
  waits up to 3 minutes (checking every 2 seconds) for a new `checked_ts` and returns the new report, or an error the
  card shows ("still checking, reload in a minute").
- The weekly post goes to an admin-only Discord channel; the card is for looking things up between posts.

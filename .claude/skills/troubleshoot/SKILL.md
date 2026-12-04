---
name: troubleshoot
description: Diagnose LomboAudit problems from doctor output, the report and logs. Use when the app fails to start, doctor shows FAIL, a check says "not checked", the report looks wrong, or the weekly message does not arrive.
---

# Troubleshoot LomboAudit

Start with `lombo-audit doctor`, then `lombo-audit plan`. The full table is in `docs/troubleshooting.md`.

| You see | It means | Fix |
|---|---|---|
| `[FAIL] settings: LOMBO_AUDIT_X ...` (exit 2) | A setting is missing or invalid; the message names it. | Fix that variable in `.env`; restart. |
| `Jellyfin reachable: ... <urlopen error>` | Jellyfin cannot be reached at that URL from the container. | Use the compose service name or the LAN address; check the port and the shared network. |
| `... HTTP 401` | That service refused the key. | Copy the key again (Jellyfin: Dashboard > API Keys; Sonarr/Radarr: Settings > General). |
| `[WARN] Playback Reporting plugin: not installed` | No transcode section. | Install the plugin from Jellyfin's catalogue and restart Jellyfin, or ignore it. |
| A list says `not checked` | Its service is not set, or did not answer (see `Errors:`). | Set the service, or fix what `doctor` says about it. |
| `Only the first 500 of N shows ...` | The per-episode checks stop at 500 shows to keep Sonarr's load down. | Expected on big libraries; raise `SERIES_CAP` in `audit.py` if you must. |
| No weekly message | Dry run is on, the webhook is empty, or a report went out less than `INTERVAL_SECONDS` ago (`/data/last-run`). | Check `doctor`'s mode and webhook lines. |
| `webhook failed` | The webhook refused the message; the loop tries again next hour. | Test it with `curl -X POST -H 'Content-Type: application/json' -d '{"content":"test"}' <url>`. |
| `could not write /data/last-run` | The data folder is not writable, so a restart sends the report again. | `sudo chown 999 data`. |

Logs: `docker compose logs --tail 200 lombo-audit`. When reporting a bug, include `doctor` output with keys and
URLs removed.

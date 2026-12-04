# Troubleshooting

## Contents

- [Start with doctor](#start-with-doctor)
- [Doctor lines](#doctor-lines)
- [The report looks wrong](#the-report-looks-wrong)
- [The weekly message does not arrive](#the-weekly-message-does-not-arrive)

## Start with doctor

`lombo-audit doctor` checks every configured service and prints one line each. Remove hostnames, addresses and keys
before sharing the output.

## Doctor lines

| Line | Meaning and fix |
|---|---|
| `[FAIL] settings: LOMBO_AUDIT_...` | A setting is missing or invalid; the message names it. |
| `Jellyfin reachable` fails | Wrong URL, or Jellyfin is down. From the container, `http://jellyfin:8096` needs a shared network. |
| `Jellyfin API key accepted: ... HTTP 401` | Wrong key: create one in Dashboard > API Keys. |
| `[WARN] Playback Reporting plugin: not installed` | The transcode section is skipped. Install the plugin from the catalogue and restart Jellyfin, or ignore it. |
| `[FAIL] Playback Reporting plugin: ...` | The plugin is there but failed. Check Jellyfin's log. |
| `[FAIL] Sonarr` or a Radarr name | Wrong URL or key for that app (Settings > General). |

## The report looks wrong

- **A list says "not checked".** Its service is not set, or it failed: see the `Errors:` part of the report.
- **A season is listed as missing but is downloading.** The queue could not be read (an error says so), or the
  download is not in Sonarr's queue (added by hand to the download client).
- **"No English" lists a subtitled film.** The subtitles are not known to Sonarr/Radarr (an external file added later,
  or a rescan is due). Rescan the title in Sonarr/Radarr.
- **A 4K copy is listed as a duplicate.** Its path has neither `4k` nor `2160p` in it. Put 4K copies in a folder or
  library whose path says so.
- **No transcodes, though people watch.** The plugin only knows plays from after it was installed.

## The weekly message does not arrive

- `doctor` shows `mode: dry run`: set `LOMBO_AUDIT_DRY_RUN=false`.
- `doctor` shows `webhook: not set`.
- A report went out less than `LOMBO_AUDIT_INTERVAL_SECONDS` ago (see `/data/last-run`).
- The log shows `webhook failed`: the loop tries again an hour later. Test the URL with
  `curl -X POST -H 'Content-Type: application/json' -d '{"content":"test"}' <url>`.
- `could not write /data/last-run`: the folder is not writable (`sudo chown 999 data`). The report still goes out, but
  a restart sends it again.

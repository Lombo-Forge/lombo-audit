# How it works

## Contents

- [What it reads](#what-it-reads)
- [The checks](#the-checks)
- [Transcodes](#transcodes)
- [When a service does not answer](#when-a-service-does-not-answer)
- [What it never does](#what-it-never-does)
- [What was cut](#what-was-cut)

## What it reads

| Service | Calls | Used for |
|---|---|---|
| Jellyfin (required) | `GET /Items` (movies and series, with provider ids and paths, 500 a page) | duplicate copies |
| Jellyfin's Playback Reporting plugin (optional) | `POST /user_usage_stats/submit_custom_query` with one fixed `SELECT` | transcodes |
| Sonarr (optional) | `GET /api/v3/series`, `/api/v3/queue`, `/api/v3/episodefile?seriesId=` (one call per show, at most 500 shows) | missing episodes; the language, bitrate and probe checks per show |
| Radarr, one or more (optional) | `GET /api/v3/movie` | the language, bitrate and probe checks per movie |

## The checks

Each list shows the first 25 rows and the total. Thresholds are deliberately conservative: a short, accurate list
beats a long one nobody reads.

| List | A title is listed when | Never listed |
|---|---|---|
| Missing episodes | a monitored season of a monitored show has some files but fewer than its aired episodes, and nothing for that season is in Sonarr's download queue | specials (season 0), a season with no files at all (a request that never started), unmonitored seasons, a season still downloading |
| Duplicate copies | two or more Jellyfin movies (or two series) share a TMDB or TVDB id | a copy whose path has `4k` or `2160p` in it beside one that does not (a 4K library next to a 1080p one is by design); items with no provider id |
| No English | a file has no English audio **and** no English subtitles | a subtitled film; a file with any unknown audio track (`und`, `unknown`, `mul`...) or no language at all: it is never judged on a guess |
| Low bitrate | the file's overall bitrate (size over runtime, video and audio together) is under the floor for its picture height: 4K under 6 Mbps, 1080p under 1.5, 720p under 0.8, anything smaller under 0.4 | anything shorter than 20 minutes (too little to judge); files that failed the probe |
| Probe failed | Sonarr or Radarr has no media info for the file (no codec and no runtime), which often means it will not play | |

Sonarr and Radarr write languages as ISO codes joined by `/` (`eng/eng/spa`) and older versions as names
(`English / French`); both are understood. The language is a setting: `LOMBO_AUDIT_LANGUAGE=French,fre,fra,fr`
checks for French instead (the first word is the name shown, the rest are every spelling that counts).

For a show, each check gives one line with counts ("3 of 10 episodes have no English audio or subtitles"), not one
line per episode. With more than one Radarr, each movie line names the Radarr it came from.

## Transcodes

The plugin records every playback with a method: `DirectPlay`, `DirectStream`, or
`Transcode (v:<video codec or direct> a:<audio codec or direct>)`. The report adds up the last
`LOMBO_AUDIT_TRANSCODE_DAYS` (30 by default) and shows:

- the hours played, transcoded and repackaged (a direct stream, or a transcode where both streams are `direct`: cheap);
- two kinds of transcode, each with a hint on what usually helps:
  - **Video converted** (`v:` is a codec): the costly kind. Often HEVC or AV1, HDR, 10-bit, burned-in image subtitles,
    or a bitrate limit below the file's. Setting the app's quality to Maximum, picking a text subtitle track, or keeping
    an H.264 copy fixes most of it.
  - **Audio only** (`v:direct`): cheap, usually DTS or TrueHD on a TV or soundbar.
- the top 10 apps and the top 10 people by transcoded hours, each with its share and its main kind.

The plugin does not record Jellyfin's transcode reasons, so the hints are by what was converted rather than why. When
the plugin is not installed (Jellyfin answers 404), the section is skipped with a note.

## When a service does not answer

It drops only its own checks: the list says "not checked" and the report's `Errors:` names the service and the HTTP
code. If Sonarr's download queue cannot be read, missing episodes are still listed, with a warning that seasons still
downloading may show. A show whose files cannot be read is skipped; after 11 such failures the per-show checks stop.

## What it never does

It never writes to Jellyfin, Sonarr or Radarr: no PUT, DELETE or command calls. The only POST is the plugin's query, a
fixed `SELECT` whose one variable part is a date the app makes itself. `plan` sends nothing and writes nothing; `run`
writes one timestamp to `LOMBO_AUDIT_STATE_FILE`.

## What was cut

This started as a card in a private admin panel. Left out here: the panel and its "Check now" button (with its
five-minute guard), the database it stored the result in, the poller that recorded sessions every 30 seconds (the
plugin does that job), and the ten-minute wait before the very first audit after a start.

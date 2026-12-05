<p align="center"><img src="assets/banner.svg" alt="LomboAudit" width="100%"></p>

<p align="center">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/github/license/Lombo-Forge/lombo-audit"></a>
  <a href="https://github.com/Lombo-Forge/lombo-audit/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-audit/ci.yml?branch=main&label=CI"></a>
  <a href="https://github.com/Lombo-Forge/lombo-audit/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-audit/codeql.yml?branch=main&label=CodeQL"></a>
  <a href="https://github.com/Lombo-Forge/lombo-audit/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Lombo-Forge/lombo-audit?include_prereleases"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <a href="https://ko-fi.com/datlombardo"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white"></a>
</p>

# LomboAudit

A weekly, read-only check of a Jellyfin library: seasons with missing episodes, duplicate copies, files with no
English audio or subtitles, files with a low bitrate for their resolution, files Sonarr or Radarr could not read, and
which apps and people cause transcodes. It prints the report and can post it to a webhook. It never changes anything.

```text
$ lombo-audit plan
Library audit, 2026-12-04 10:00 UTC

Missing episodes: 1
  - Example Show: Missing episodes: S02 6/10

Duplicate copies: 1
  - Example Movie (2020): 2 copies: /media/movies/Example Movie (2020)/a.mkv | /media/movies/Example Movie (2020) copy/a.mkv

No English: none

Low bitrate: 1
  - Another Movie (1999) [Radarr]: 1.12 Mbps at 1080p

Probe failed: none

Transcodes, last 30 days
  4.5 h played, 3.0 h transcoded (67%), 0.0 h repackaged (cheap)
  Video converted: 2.0 h. The device could not take the picture as it is: ...
  Audio only: 1.0 h. Only the sound was converted (often DTS or TrueHD on a TV or soundbar). ...
  By app:
    - Example TV App: 2.0 of 2.0 h transcoded (100%), mostly video converted
    - Jellyfin Web: 1.0 of 2.5 h transcoded (40%), mostly audio only
  By person:
    - Sam: 3.0 of 4.5 h transcoded (67%), mostly video converted

Errors:
  - Radarr 4K did not answer (HTTP 503)
```

## Contents

- [Install in a minute](#install-in-a-minute)
- [Commands](#commands)
- [Settings](#settings)
- [What stays the same in 1.x](#what-stays-the-same-in-1x)
- [What is not verified](#what-is-not-verified)
- [FAQ](#faq)
- [Go further](#go-further)
- [Contributing and licence](#contributing-and-licence)

## Install in a minute

1. Create a Jellyfin API key (Dashboard > API Keys). Optional: the Sonarr and Radarr keys (Settings > General), and
   Jellyfin's Playback Reporting plugin for the transcode section.
2. Copy `.env.example` to `.env` and fill in the URLs and keys.
3. Start it:
   ```sh
   mkdir data && sudo chown 999 data
   docker compose -f compose.example.yaml up -d
   docker compose -f compose.example.yaml exec lombo-audit lombo-audit doctor
   ```

It starts in dry-run mode and sends nothing. Run `lombo-audit plan` to see the report, then set
`LOMBO_AUDIT_DRY_RUN=false` to get it on your webhook once a week. More in [docs/setup.md](docs/setup.md).

**Building it into your own dashboard** (a card with the last report, a "Check now" button): follow
[docs/integrate.md](docs/integrate.md). It is written so a coding agent can follow it and fit it to your project.

## Commands

| Command | What it does |
|---|---|
| `lombo-audit doctor` | Checks your settings and that every service answers with its key, and whether the Playback Reporting plugin is there. Exit code 1 if anything fails. |
| `lombo-audit plan` | Prints the report. Never sends or writes anything. |
| `lombo-audit run [--loop]` | Prints the report and posts it to the webhook (only when `DRY_RUN=false`). `--loop` sends one every `LOMBO_AUDIT_INTERVAL_SECONDS` (a week), remembered across restarts. |

Every check and its thresholds are explained in [docs/how-it-works.md](docs/how-it-works.md).

## Settings

Everything is an environment variable, listed with defaults in [.env.example](.env.example).

| Setting | Default | What it does |
|---|---|---|
| `LOMBO_AUDIT_JELLYFIN_URL`, `LOMBO_AUDIT_JELLYFIN_API_KEY` | required | Jellyfin. |
| `LOMBO_AUDIT_SONARR_URL`, `LOMBO_AUDIT_SONARR_API_KEY` | empty | Sonarr; empty skips missing episodes and the episode checks. |
| `LOMBO_AUDIT_RADARR_URLS`, `LOMBO_AUDIT_RADARR_API_KEYS`, `LOMBO_AUDIT_RADARR_NAMES` | empty | One or more Radarr, comma-separated, in the same order. |
| `LOMBO_AUDIT_LANGUAGE` | `English,eng,en` | The language every file should have as audio or subtitles: the name shown, then every spelling. |
| `LOMBO_AUDIT_TRANSCODE_DAYS` | `30` | How far back the transcode section looks. |
| `LOMBO_AUDIT_WEBHOOK_URL` | empty | Where `run` posts the report. |
| `LOMBO_AUDIT_DRY_RUN` | `true` | While true, `run` only prints. |
| `LOMBO_AUDIT_INTERVAL_SECONDS` | `604800` | Time between reports with `--loop` (at least an hour). |
| `LOMBO_AUDIT_STATE_FILE` | `/data/last-run` | When the last report went out. |
| `LOMBO_AUDIT_REPORT_FILE` | empty | `run` also writes the report here as JSON, for a dashboard (in dry run too). The shape is [the report](docs/architecture.md#the-report) plus `checked_ts`. |
| `LOMBO_AUDIT_RUN_NOW_FILE` | empty | With `run --loop`, a file made at this path starts a report within a minute and is then removed: a dashboard's "check now". |

## What stays the same in 1.x

The command names and their options, the `LOMBO_AUDIT_*` setting names and what they mean, and the report's JSON shape in [docs/architecture.md](docs/architecture.md#the-report) will not change in 1.x. New commands, settings and fields can be added, and a new setting has a default that
keeps the old behaviour. Something that has to go is named in the release notes of the release before it is removed.
It stays read-only: it never writes to Jellyfin, Sonarr or Radarr.

## What is not verified

- **Against a real Jellyfin 12.4 (throwaway container):** `doctor`, `plan`, the item listing and duplicates (with the 4K
  copy left out), the Playback Reporting plugin 19.0.0.0 query (real playbacks recorded as `DirectPlay`,
  `Transcode (v:h264 a:aac)` and `Transcode (v:direct a:aac)`), and the 404 without the plugin.
- **Sonarr and Radarr were not run for real here.** Their checks are tested against fake servers that return the shapes
  the code expects; the same checks ran read-only against a real Sonarr and Radarr in the private setup this app came
  from, but that is a different code base.
- Webhook delivery was tested only against a fake receiver, not Discord or Slack.

## FAQ

**Is it safe to try?** Yes. It only reads, and dry run is the default.

**Does it fix anything?** No. It lists what to look at; you decide what to do.

**Why does a large library take a while?** It reads every show's episode files from Sonarr, one show at a time with a
short pause, at most 500 shows.

**Can I get ntfy, Gotify or email?** Point the webhook at a bridge such as Apprise.

## Go further

The quick start above is the whole app; nothing here is needed to use it. When you want more:

- **Tune it:** every setting is in [Settings](#settings) and [.env.example](.env.example).
- **Build it into your own dashboard:** [docs/integrate.md](docs/integrate.md): a card with the last report and a "Check now" button.
- **Change what it does:** open this repository in a coding agent and ask for the change; its `adapt` skill
  (`.claude/skills/adapt/`) keeps the safety checks in place. How the code is laid out: [docs/architecture.md](docs/architecture.md).
- **Wire it into a whole server**, next to the other Lombo-Forge apps, the way the author's is:
  [the map](https://github.com/Lombo-Forge/lombo/blob/main/docs/integrate.md).

## Contributing and licence

Contribution, security and conduct rules come from the [Lombo-Forge organisation](https://github.com/Lombo-Forge/.github). Licensed under [GPL-3.0](LICENSE). Credits are in [NOTICE.md](NOTICE.md). Not affiliated with or endorsed by the Jellyfin, Sonarr or Radarr projects.

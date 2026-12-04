# Setup

## Contents

- [What you need](#what-you-need)
- [Steps](#steps)
- [Several Radarr](#several-radarr)
- [Another language](#another-language)
- [Webhooks](#webhooks)
- [Running without Docker](#running-without-docker)

## What you need

- Jellyfin and an API key (Dashboard > API Keys).
- Optional: Sonarr and Radarr with their API keys (Settings > General). Without them only duplicates and transcodes are checked.
- Optional: Jellyfin's **Playback Reporting** plugin (Dashboard > Plugins > Catalog), for the transcode section. It
  only knows plays from after it was installed.
- Optional: a webhook URL (Discord, Slack, or a bridge such as Apprise for ntfy, Gotify or email).

## Steps

1. Copy `.env.example` to `.env` and fill in the URLs and keys for the services you use.
2. Make the data folder writable by the container user: `mkdir data && sudo chown 999 data`.
3. `docker compose -f compose.example.yaml up -d`.
4. `docker compose -f compose.example.yaml exec lombo-audit lombo-audit doctor` and fix every `[FAIL]`.
5. `... exec lombo-audit lombo-audit plan` to see the report. Nothing is sent.
6. Set `LOMBO_AUDIT_DRY_RUN=false` and restart. The first report goes out at once, then one a week
   (`LOMBO_AUDIT_INTERVAL_SECONDS`). The time of the last one is kept in `/data/last-run`, so a restart does not send
   it again; delete that file to get one now.

## Several Radarr

List them comma-separated, keys in the same order:

```sh
LOMBO_AUDIT_RADARR_URLS=http://radarr:7878,http://radarr-4k:7878
LOMBO_AUDIT_RADARR_API_KEYS=changeme,changeme
LOMBO_AUDIT_RADARR_NAMES=Radarr,Radarr 4K
```

## Another language

`LOMBO_AUDIT_LANGUAGE` is the name to show, then every spelling Sonarr and Radarr may use for it:
`German,ger,deu,de`, `Spanish,spa,es`, `French,fre,fra,fr`.

## Webhooks

The report is posted as JSON with the text under `content` (Discord) and `text` (Slack), split into parts under 1900
characters, at most 10 parts. For ntfy, Gotify or email, point it at a bridge such as Apprise.

## Running without Docker

```sh
pip install .
set -a; . ./.env; set +a
LOMBO_AUDIT_STATE_FILE=./last-run lombo-audit doctor
lombo-audit plan
```

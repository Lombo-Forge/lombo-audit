# Security notes

## Contents

- [What it can reach](#what-it-can-reach)
- [The plugin endpoint runs any SQL](#the-plugin-endpoint-runs-any-sql)
- [What it writes](#what-it-writes)
- [What the report shows](#what-the-report-shows)

## What it can reach

It holds API keys for Jellyfin, Sonarr and Radarr. Those keys can change things in those apps; this app only reads.
Give it its own Jellyfin key so you can revoke it alone. It opens no port.

## The plugin endpoint runs any SQL

The Playback Reporting plugin's `submit_custom_query` endpoint runs whatever SQL it is sent, including `INSERT` and
`DELETE` on the plugin's own database (seen on a throwaway Jellyfin with plugin 19.0.0.0). Anyone with an
administrator key can do that, with or without this app. This app sends one fixed `SELECT` (`PLAYBACK_QUERY` in
`clients.py`); the only variable part is a date it makes itself and checks (`YYYY-MM-DD`).

## What it writes

One file: `LOMBO_AUDIT_STATE_FILE`, a Unix timestamp. Written by `run` only, to a temporary name and renamed.

## What the report shows

Titles, file paths (for duplicates), Jellyfin user names and app and device names (for transcodes). It goes to your
console and, when set, to your webhook. Think about who can read that webhook's channel.

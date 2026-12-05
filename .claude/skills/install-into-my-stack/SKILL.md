---
name: install-into-my-stack
description: Help a user install LomboAudit next to their own Jellyfin (and optionally Sonarr and Radarr) and verify it with doctor. Use when someone asks to set it up, install it, or add it to their compose file or server.
---

# Install LomboAudit into the user's stack

Ask, one question at a time, and use their answers (never assume a layout):

1. **How do you run Jellyfin?** Docker compose, a single `docker run`, or installed directly on the machine?
   - Compose: add the `lombo-audit` service from `compose.example.yaml` to their file and join Jellyfin's network, so the URL can be `http://<jellyfin service name>:8096`.
   - Docker run or direct install: use the machine's address and port, e.g. `http://192.0.2.10:8096` (their real one, only in their own `.env`).
2. **Create an API key:** Jellyfin, Dashboard, API Keys, +. Name it after the app.
3. **Sonarr and Radarr (optional):** their URLs and API keys (Settings > General). Several Radarr (e.g. a 4K one) go
   comma-separated in `LOMBO_AUDIT_RADARR_URLS` and `LOMBO_AUDIT_RADARR_API_KEYS`, in the same order, with names in
   `LOMBO_AUDIT_RADARR_NAMES`.
4. **Transcodes (optional):** do they have Jellyfin's Playback Reporting plugin (Dashboard > Plugins > Catalog)? Without it that section is skipped.
5. **Language:** is English the language every file should have as audio or subtitles? If not, set `LOMBO_AUDIT_LANGUAGE` (e.g. `French,fre,fra,fr`).
6. **Optional webhook:** Discord, Slack or a bridge. Leave `LOMBO_AUDIT_WEBHOOK_URL` empty if not.
7. **Write `.env`** from `.env.example`. Keep `LOMBO_AUDIT_DRY_RUN=true`. `.env` is git-ignored; never print a key back.
8. **Start it and check:** `mkdir data && sudo chown 999 data`, `docker compose up -d`, then
   `docker compose exec lombo-audit lombo-audit doctor`. Every line must say `ok` (a `WARN` for the plugin is fine if they skip transcodes).
9. **Show the report:** `lombo-audit plan`. Walk through it with the user; nothing is sent.
10. **Send it weekly only when they say so:** set `LOMBO_AUDIT_DRY_RUN=false` and restart.

11. **More than the basic install?** If they want the report in their own dashboard or a "Check now" button, follow
    `docs/integrate.md` step by step and fit it to their project (their web framework, their compose file); end with
    its "Check that it works" list.

If `doctor` fails, read the `troubleshoot` skill.

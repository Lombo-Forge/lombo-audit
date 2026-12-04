# AGENTS.md

Notes for an AI coding agent (or a person) working in this repo. `CLAUDE.md` pulls this file in.


## What this is

LomboAudit is a small Python 3.12 program that runs beside a Jellyfin server and reports, once a week, what in the
library needs a look: missing episodes, duplicate copies, files with no English (configurable), low bitrate, files
Sonarr/Radarr could not read, and transcodes by app and person (from the Playback Reporting plugin). It only reads.
Standard library only (add a dependency only when it clearly earns its place).

## Layout

| Path | What |
|---|---|
| `src/lombo_audit/core.py` | The checks, the transcode summary and the report text. Pure: no network, disk or clock. Thresholds at the top. |
| `src/lombo_audit/audit.py` | Calls every service and feeds `core.py`; a failing service drops only its own checks. |
| `src/lombo_audit/clients.py` | Jellyfin, Sonarr and Radarr clients (GET only, plus the plugin's fixed `SELECT`). |
| `src/lombo_audit/http.py` | The one JSON-over-HTTP client; failures become `ApiError` with the HTTP status. |
| `src/lombo_audit/cli.py` | `doctor`, `plan`, `run`. The only place that prints and reads the clock. |
| `src/lombo_audit/config.py` | Settings from `LOMBO_AUDIT_*` environment variables (`SETTINGS` lists them). |
| `src/lombo_audit/notify.py` | Webhook posts, split into parts under 1900 characters. |
| `src/lombo_audit/state.py` | The time of the last report, so `run --loop` sends one a week across restarts. |
| `tests/` | pytest, with fake Jellyfin, Sonarr, Radarr and webhook servers in `conftest.py`. |
| `scripts/leak-check.sh` | Fails when private or personal strings appear. CI runs it. |
| `docs/` | One topic per file, each with a `## Contents` list. |

## Rules

- **Keep `core.py` pure.** If a rule needs data, pass it in. That is what makes it testable.
- **Read-only.** Never add a call that writes to Jellyfin, Sonarr or Radarr. The plugin endpoint runs any SQL: send only
  the fixed `SELECT` in `clients.py`, never user input.
- **Safe by default.** `DRY_RUN` defaults to true. `plan` must never send or write anything.
- **Conservative checks.** Never flag on a guess (an unknown language, a short clip, a file that failed the probe).
  A short accurate list beats a long one nobody reads.
- **A new setting** goes in `config.py` (validated, message names the variable, listed in `SETTINGS`) and
  `.env.example` (one comment line; a test keeps them in step).
- **Fail with a message, not a traceback.** Wrap outside calls; the loop survives one bad round.
- **Never put private details in the repo:** real hostnames, IPs, webhook URLs, API keys, local
  paths. Use `jellyfin.example.com`, `/mnt/media`, `changeme`. `scripts/leak-check.sh` enforces it;
  patterns live in `scripts/leak-patterns.txt`.
- Plain language in docs and messages. Call a PC used for encoding a "main PC with a discrete
  graphics card". Never call anything "official" or imply the Jellyfin project made it.
- The Lombo look (every icon has the Lombo L) is in `docs/branding.md`.

## Test

```sh
pip install -e '.[dev]'
pre-commit install            # once: runs the checks below before every commit
pre-commit run --all-files    # ruff lint + format, strict mypy, file hygiene, leak check
pytest -q --cov               # tests with coverage (the gate is `fail_under` in pyproject.toml)
```

These are the same checks CI runs (one config: `.pre-commit-config.yaml` and `pyproject.toml`), so what passes
locally passes there. The tooling is the same in every Lombo-Forge repo: ruff for lint and format, strict mypy,
pytest. Do not loosen a rule to make a change pass; fix the code, or say why in a comment next to a narrow `noqa`.

Without Python installed: `docker run --rm -v "$PWD:/w" -w /w python:3.12-slim sh -c "pip install -q -e '.[dev]' && pytest -q"`.
Tests use a fake server; before claiming a Jellyfin behaviour works, check it against a throwaway
Jellyfin container, never someone's real server.

## Working efficiently

- Optional tools that live in your own profile, not in this repo. Skip any you do not have.
- Graphify: build the code-only graph with `graphify update .` (never `/graphify .`, which costs tokens) and run
  `graphify query "<question>"` before grepping. `graphify-out/` is generated and gitignored; INFERRED edges are guesses.
- Ponytail: the smallest change that fully solves the task. Keep diffs small and focused.

## Skills (`.claude/skills/`)

- `install-into-my-stack`: help a user put the app into their setup and run `doctor`.
- `troubleshoot`: read `doctor` output and logs.
- `adapt`: change the checks, thresholds or settings safely.

More: `docs/architecture.md` (module contracts), `docs/how-it-works.md` (every check), `docs/security.md`.

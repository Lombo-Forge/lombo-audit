"""Gathers everything for one report. Read-only. A service that fails drops only its own checks and is named under
"errors"; this function never raises for one."""

import time
from typing import Any

from . import core
from .clients import Arr, Jellyfin
from .http import ApiError

SERIES_CAP = 500  # most series whose files are read one by one
MAX_ERRORS = 12
PAUSE = 0.05  # seconds between two series, to be gentle with Sonarr


def _why(e: Exception) -> str:
    return f"HTTP {e.status}" if isinstance(e, ApiError) and e.status else type(e).__name__


def collect(
    jellyfin: Jellyfin,
    sonarr: Arr | None,
    radarrs: list[Arr],
    lang: core.Language,
    since: str,
    days: int,
) -> dict[str, Any]:
    lists: dict[str, list[core.Row] | None] = dict.fromkeys(core.LISTS)
    errors: list[str] = []
    notes: list[str] = []

    def add(found: dict[str, list[core.Row]]) -> None:
        for k, v in found.items():
            lists[k] = (lists[k] or []) + v

    for r in radarrs:
        try:
            movies = r.movies()
        except (ApiError, ValueError) as e:
            errors.append(f"{r.name} did not answer ({_why(e)})")
            continue
        add(core.movie_findings(movies, lang, r.name if len(radarrs) > 1 else ""))

    if sonarr:
        try:
            series = sonarr.series()
        except (ApiError, ValueError) as e:
            errors.append(f"Sonarr did not answer ({_why(e)})")
        else:
            try:
                queue = sonarr.queue()
            except (ApiError, ValueError):
                queue = []
                errors.append("Could not read Sonarr's download queue: seasons still downloading may show as missing")
            lists["missing"] = (lists["missing"] or []) + core.missing_episodes(series, core.queued_seasons(queue))
            # Sonarr answered, so an empty list reads "none", not "not checked"
            add({"no_language": [], "low_bitrate": [], "probe_failed": []})
            if len(series) > SERIES_CAP:
                errors.append(f"Only the first {SERIES_CAP} of {len(series)} shows had their files checked")
            failures = 0
            for s in series[:SERIES_CAP]:
                try:
                    add(core.series_files_findings(s, sonarr.episode_files(int(s["id"])), lang))
                except (ApiError, ValueError, KeyError, TypeError):
                    errors.append(f"Could not read the files of {core.clean(s.get('title'))}")
                    failures += 1
                    if failures > 10:
                        break
                time.sleep(PAUSE)

    try:
        lists["duplicates"] = core.duplicates(jellyfin.titles())
    except (ApiError, ValueError) as e:
        errors.append(f"Jellyfin did not answer ({_why(e)})")

    transcodes = None
    try:
        transcodes = core.transcode_report(jellyfin.playback(since), days)
    except ApiError as e:
        if e.status == 404:
            notes.append("Transcodes skipped: the Playback Reporting plugin is not installed in Jellyfin.")
        else:
            errors.append(f"Could not read the Playback Reporting plugin ({_why(e)})")
    except ValueError as e:
        errors.append(f"Could not read the Playback Reporting plugin ({_why(e)})")

    return {**core.shape(lists), "transcodes": transcodes, "notes": notes, "errors": errors[:MAX_ERRORS]}

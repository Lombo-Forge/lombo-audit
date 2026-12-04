"""Jellyfin, Sonarr and Radarr clients. Read-only: GET calls only, plus the Playback Reporting plugin's
query, which is a POST carrying a fixed SELECT."""

from typing import Any, cast

from .http import Client

ITEM_PAGE = 500
MAX_ITEMS = 20000  # safety cap on the Jellyfin item listing
QUEUE_PAGE = 200
MAX_QUEUE_PAGES = 25

# Seconds watched per person, app, device and method. ReplaceUserId makes the plugin answer with names instead of
# ids (and rename the column to UserName). The date is the only variable part and the app makes it itself.
PLAYBACK_QUERY = (
    "SELECT UserId, ClientName, DeviceName, PlaybackMethod, SUM(PlayDuration) FROM PlaybackActivity "
    "WHERE DateCreated >= '{since}' GROUP BY UserId, ClientName, DeviceName, PlaybackMethod"
)


class Jellyfin(Client):
    def __init__(self, base_url: str, api_key: str, timeout: float = 30):
        super().__init__("Jellyfin", base_url, {"Authorization": f'MediaBrowser Token="{api_key}"'}, timeout)

    def public_info(self) -> dict[str, Any]:
        """Server name and version. Needs no key, so it tells 'unreachable' apart from 'bad key'."""
        return cast(dict[str, Any], self.get("/System/Info/Public", auth=False))

    def info(self) -> dict[str, Any]:
        """Needs a valid key."""
        return cast(dict[str, Any], self.get("/System/Info"))

    def titles(self) -> list[dict[str, Any]]:
        """Every movie and series with its provider ids and path, paged."""
        out: list[dict[str, Any]] = []
        for start in range(0, MAX_ITEMS, ITEM_PAGE):
            page = (
                self.get(
                    "/Items",
                    IncludeItemTypes="Movie,Series",
                    Recursive="true",
                    CollapseBoxSetItems="false",  # else a collection hides its members
                    Fields="ProviderIds,Path",
                    StartIndex=start,
                    Limit=ITEM_PAGE,
                )
                or {}
            ).get("Items") or []
            out += page
            if len(page) < ITEM_PAGE:
                break
        return out

    def playback(self, since: str) -> list[dict[str, Any]]:
        """Rows from the Playback Reporting plugin since a YYYY-MM-DD date. ApiError with status 404: no plugin."""
        if len(since) != 10 or not since.replace("-", "").isdigit():
            raise ValueError(f"not a date: {since!r}")
        data = self.request(
            "POST",
            "/user_usage_stats/submit_custom_query",
            body={"CustomQueryString": PLAYBACK_QUERY.format(since=since), "ReplaceUserId": True},
        )
        rows = []
        for r in (data or {}).get("results") or []:
            if len(r) < 5:
                continue
            try:
                seconds = float(r[4] or 0)
            except ValueError:
                continue
            rows.append({"user": r[0], "client": r[1], "device": r[2], "method": r[3], "seconds": seconds})
        return rows


class Arr(Client):
    """Sonarr or Radarr: both speak API v3."""

    def __init__(self, name: str, base_url: str, api_key: str, timeout: float = 30):
        super().__init__(name, base_url, {"X-Api-Key": api_key}, timeout)

    def system_status(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.get("/api/v3/system/status"))

    def movies(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.get("/api/v3/movie") or [])

    def series(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.get("/api/v3/series") or [])

    def episode_files(self, series_id: int) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.get("/api/v3/episodefile", seriesId=series_id) or [])

    def queue(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(1, MAX_QUEUE_PAGES + 1):
            data = self.get(
                "/api/v3/queue", page=page, pageSize=QUEUE_PAGE, includeSeries="true", includeEpisode="true"
            )
            got = (data or {}).get("records") or []
            out += got
            if len(got) < QUEUE_PAGE:
                break
        return out

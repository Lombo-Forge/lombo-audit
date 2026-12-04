"""The judging and the report text. Pure: no network, no disk, no clock, so tests need no fakes.

  - Missing episodes: a monitored season with some files but fewer than its aired episodes, nothing queued for it.
  - Duplicate copies: two Jellyfin items for one title (a 4K copy beside a non-4K one is by design).
  - No <language>: a file with no audio AND no subtitles in the chosen language (a subtitled anime is fine).
  - Low bitrate: a file whose overall bitrate is low for its picture height (a poor encode).
  - Probe failed: a file Sonarr/Radarr could not read (no media info), which often means it will not play.
  - Transcodes: from the Playback Reporting plugin, grouped by app and by person, with a hint on what helps.

Thresholds are deliberately conservative: a short, accurate list beats a long one nobody reads.
"""

import re
from dataclasses import dataclass
from typing import Any

SHOW = 25  # rows per list; the total is always given
# Lowest sensible overall bitrate (Mbps, video + audio) by picture height.
LOW_MBPS = ((2000, 6.0), (1000, 1.5), (700, 0.8), (0, 0.4))
MIN_RUNTIME_MIN = 20  # shorter than this (a short film, a clip) has too little data to judge
UNKNOWN = {"und", "unknown", "unk", "original", "mul", "zxx"}  # cannot judge: never flag on these
MAX_FIELD = 80

Row = dict[str, Any]

# Report keys, in the order they are printed. "no_language" is headed "No <language name>".
LISTS = {
    "missing": "Missing episodes",
    "duplicates": "Duplicate copies",
    "no_language": "No {lang}",
    "low_bitrate": "Low bitrate",
    "probe_failed": "Probe failed",
}

# The plugin records "Transcode (v:<codec or direct> a:<codec or direct>)". It has no reasons column, so the hint is
# by what was converted.
KINDS = {
    "video": (
        "Video converted",
        "The device could not take the picture as it is: often HEVC or AV1, HDR, 10-bit, image subtitles burned in, "
        "or a bitrate limit below the file's. Set the app's quality to Maximum, pick a text subtitle track, "
        "or keep an H.264 copy.",
    ),
    "audio": (
        "Audio only",
        "Only the sound was converted (often DTS or TrueHD on a TV or soundbar). Cheap: the picture is untouched.",
    ),
}


@dataclass(frozen=True)
class Language:
    name: str  # what the report says, e.g. "English"
    tokens: frozenset[str]  # every spelling that counts, lowercase: {"english", "eng", "en"}


def langs(s: object) -> set[str]:
    """Sonarr/Radarr write languages as ISO codes joined by '/' ('eng/eng/spa', 'chi/eng/kor') and older
    ones as names ('English / French'): both become lowercase tokens."""
    return {x.strip().lower() for x in re.split(r"[/,|]", str(s or "")) if x.strip()}


def height_of(f: Row) -> int:
    q = ((f.get("quality") or {}).get("quality") or {}).get("resolution")
    if q:
        return int(q)
    m = re.search(r"(\d+)\s*x\s*(\d+)", str((f.get("mediaInfo") or {}).get("resolution") or ""))
    return int(m.group(2)) if m else 0


def probe_failed(f: Row) -> bool:
    mi = f.get("mediaInfo")
    if not mi:
        return True
    return not (mi.get("videoCodec") or mi.get("audioCodec") or mi.get("runTime"))


def no_language(f: Row, lang: Language) -> bool:
    mi = f.get("mediaInfo") or {}
    audio = langs(mi.get("audioLanguages")) or {
        str(x.get("name")).lower() for x in f.get("languages") or [] if x.get("name")
    }
    if not audio or audio & lang.tokens or audio & UNKNOWN:
        return False  # nothing known, the language is there, or an unknown track: never flag on a guess
    return not (langs(mi.get("subtitles")) & lang.tokens)


def low_bitrate(f: Row, runtime_min: float) -> float | None:
    """Overall Mbps when it is below the floor for the picture height, else None."""
    size = float(f.get("size") or 0)
    if size <= 0 or not runtime_min or runtime_min < MIN_RUNTIME_MIN or probe_failed(f):
        return None
    mbps = size * 8 / (runtime_min * 60) / 1e6
    floor = next(v for h, v in LOW_MBPS if height_of(f) >= h)
    return round(mbps, 2) if mbps < floor else None


def _empty() -> dict[str, list[Row]]:
    return {"no_language": [], "low_bitrate": [], "probe_failed": []}


def movie_findings(movies: list[Row], lang: Language, tag: str = "") -> dict[str, list[Row]]:
    out = _empty()
    for m in movies:
        f = m.get("movieFile")
        if not f:
            continue
        name = f"{m.get('title')} ({m.get('year')})" + (f" [{tag}]" if tag else "")
        if probe_failed(f):
            out["probe_failed"].append({"title": name, "detail": "Radarr could not read this file"})
            continue
        if no_language(f, lang):
            audio = (f.get("mediaInfo") or {}).get("audioLanguages") or "unknown"
            out["no_language"].append({"title": name, "detail": f"Audio: {audio}; no {lang.name} subtitles"})
        mb = low_bitrate(f, m.get("runtime") or 0)
        if mb:
            out["low_bitrate"].append({"title": name, "detail": f"{mb} Mbps at {height_of(f)}p", "_sort": mb})
    return out


def series_files_findings(series: Row, files: list[Row], lang: Language) -> dict[str, list[Row]]:
    """One series' episode files -> at most one line per check (counts, not an episode list)."""
    out = _empty()
    title = series.get("title") or "Unknown"
    n = len(files)
    bad = sum(1 for f in files if probe_failed(f))
    if bad:
        out["probe_failed"].append({"title": title, "detail": f"{bad} of {n} episode files could not be read"})
    ok = [f for f in files if not probe_failed(f)]
    ne = sum(1 for f in ok if no_language(f, lang))
    if ne:
        detail = f"{ne} of {n} episodes have no {lang.name} audio or subtitles"
        out["no_language"].append({"title": title, "detail": detail})
    rt = series.get("runtime") or 0
    lows = [mb for mb in (low_bitrate(f, rt) for f in ok) if mb]
    if lows:
        detail = f"{len(lows)} of {n} episodes are under the floor (lowest {min(lows)} Mbps)"
        out["low_bitrate"].append({"title": title, "detail": detail, "_sort": min(lows)})
    return out


def queued_seasons(queue: list[Row]) -> set[tuple[Any, Any]]:
    """(Sonarr series id, season number) pairs with something in the download queue right now."""
    return {
        (
            (r.get("series") or {}).get("id") or r.get("seriesId"),
            (r.get("episode") or {}).get("seasonNumber", r.get("seasonNumber")),
        )
        for r in queue or []
    }


def missing_episodes(series_list: list[Row], downloading: set[tuple[Any, Any]] | None = None) -> list[Row]:
    """A season still downloading is not a gap; nor are specials, a season with no files at all (a request that
    never started) or an unmonitored season."""
    downloading = downloading or set()
    out = []
    for s in series_list:
        if not s.get("monitored", True):
            continue
        gaps = []
        for se in s.get("seasons") or []:
            st = se.get("statistics") or {}
            have, want = int(st.get("episodeFileCount") or 0), int(st.get("episodeCount") or 0)
            number = se.get("seasonNumber")
            if se.get("monitored") and number and 0 < have < want and (s.get("id"), number) not in downloading:
                gaps.append(f"S{int(number):02d} {have}/{want}")
        if gaps:
            more = " ..." if len(gaps) > 6 else ""
            detail = "Missing episodes: " + ", ".join(gaps[:6]) + more
            out.append({"title": s.get("title") or "Unknown", "detail": detail})
    return out


def is_4k(path: object) -> bool:
    p = str(path or "").lower()
    return "4k" in p or "2160p" in p


def duplicates(items: list[Row]) -> list[Row]:
    """Jellyfin movies/series sharing a provider id. 4K and non-4K copies of one title are by design."""
    groups: dict[tuple[Any, Any, bool], list[Row]] = {}
    for it in items:
        ids = it.get("ProviderIds") or {}
        key = ids.get("Tmdb") or ids.get("Tvdb")
        if not key:
            continue
        groups.setdefault((it.get("Type"), key, is_4k(it.get("Path"))), []).append(it)
    out = []
    for (_t, _k, four_k), g in groups.items():
        if len(g) > 1:
            paths = " | ".join(str(x.get("Path") or "?") for x in g[:3])
            detail = f"{len(g)} copies{' (4K)' if four_k else ''}: {paths}"
            out.append({"title": g[0].get("Name") or "Unknown", "detail": detail})
    return out


def shape(lists: dict[str, list[Row] | None]) -> dict[str, Any]:
    """Sorted, first SHOW rows with the total. None stays None: that check did not run."""
    res: dict[str, Any] = {}
    for k, rows in lists.items():
        if rows is None:
            res[k] = None
            continue
        rows = sorted(rows, key=lambda r: (r.get("_sort", 0), str(r["title"]).lower()))
        res[k] = {
            "total": len(rows),
            "rows": [{kk: v for kk, v in r.items() if not kk.startswith("_")} for r in rows[:SHOW]],
        }
    return res


# --- transcodes ---------------------------------------------------------------------------------------------


def clean(s: object, limit: int = MAX_FIELD) -> str:
    return " ".join(str(s or "").split())[:limit]


def classify(method: object) -> tuple[str, str | None]:
    """A plugin PlaybackMethod -> (direct | stream | transcode, kind). A remux ('v:direct a:direct') is a stream."""
    m = str(method or "").strip()
    if not m.lower().startswith("transcode"):
        return ("stream", None) if m.lower() == "directstream" else ("direct", None)
    parts = dict(re.findall(r"\b([va]):\s*([^\s)]+)", m))
    video, audio = parts.get("v", "").lower(), parts.get("a", "").lower()
    if video == "direct" and audio == "direct":
        return "stream", None
    if video == "direct":
        return "transcode", "audio"
    return "transcode", "video"  # also an old row with no codecs: assume the costly kind


def _hours(s: float) -> float:
    return round(s / 3600, 1)


def transcode_report(rows: list[Row], days: int) -> dict[str, Any]:
    """Rows: {"user", "client", "device", "method", "seconds"}. Groups by app and by person, top 10 each."""
    total = sum(float(r["seconds"]) for r in rows)
    tagged = [(r, *classify(r.get("method"))) for r in rows]
    trans = sum(float(r["seconds"]) for r, how, _k in tagged if how == "transcode")
    stream = sum(float(r["seconds"]) for r, how, _k in tagged if how == "stream")
    kinds: dict[str, float] = {}
    for r, how, kind in tagged:
        if how == "transcode" and kind:
            kinds[kind] = kinds.get(kind, 0) + float(r["seconds"])

    def group(key: str) -> list[Row]:
        g: dict[str, dict[str, Any]] = {}
        for r, how, kind in tagged:
            e = g.setdefault(clean(r.get(key)) or "Unknown", {"seconds": 0.0, "transcode": 0.0, "kinds": {}})
            e["seconds"] += float(r["seconds"])
            if how == "transcode" and kind:
                e["transcode"] += float(r["seconds"])
                e["kinds"][kind] = e["kinds"].get(kind, 0) + float(r["seconds"])
        out: list[Row] = []
        for name, e in g.items():
            if not _hours(e["seconds"]):  # a few seconds would read "0 of 0 h (100%)"
                continue
            top = max(e["kinds"], key=e["kinds"].get) if e["kinds"] else None
            out.append(
                {
                    "name": name,
                    "hours": _hours(e["seconds"]),
                    "transcode_hours": _hours(e["transcode"]),
                    "pct": round(100 * e["transcode"] / e["seconds"]) if e["seconds"] else 0,
                    "top": KINDS[top][0] if top else None,
                    "hint": KINDS[top][1] if top else "",
                }
            )
        out.sort(key=lambda x: (-float(x["transcode_hours"]), -float(x["hours"]), str(x["name"]).lower()))
        return out[:10]

    return {
        "days": days,
        "hours": _hours(total),
        "transcode_hours": _hours(trans),
        "stream_hours": _hours(stream),
        "pct": round(100 * trans / total) if total else 0,
        "kinds": [
            {"name": KINDS[k][0], "hours": _hours(v), "hint": KINDS[k][1]}
            for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])
        ],
        "clients": group("client"),
        "people": group("user"),
    }


# --- text ---------------------------------------------------------------------------------------------------


def render(report: dict[str, Any], lang: Language) -> str:
    lines = [f"Library audit, {report.get('checked_at', '')}".rstrip(", ")]
    for key, heading in LISTS.items():
        heading = heading.format(lang=lang.name)
        got = report.get(key)
        lines.append("")
        if got is None:
            lines.append(f"{heading}: not checked")
            continue
        if not got["total"]:
            lines.append(f"{heading}: none")
            continue
        shown = len(got["rows"])
        lines.append(f"{heading}: {got['total']}" + (f" (first {shown} shown)" if shown < got["total"] else ""))
        lines += [f"  - {clean(r['title'], 120)}: {clean(r['detail'], 300)}" for r in got["rows"]]
    t = report.get("transcodes")
    if t is not None:
        lines += ["", f"Transcodes, last {t['days']} days"]
        if not t["hours"]:
            lines.append("  Nothing played in this window.")
        else:
            lines.append(
                f"  {t['hours']} h played, {t['transcode_hours']} h transcoded ({t['pct']}%), "
                f"{t['stream_hours']} h repackaged (cheap)"
            )
            lines += [f"  {k['name']}: {k['hours']} h. {k['hint']}" for k in t["kinds"]]
            for title, key in (("By app", "clients"), ("By person", "people")):
                rows = [x for x in t[key] if x["transcode_hours"]]
                if rows:
                    lines.append(f"  {title}:")
                    lines += [
                        f"    - {x['name']}: {x['transcode_hours']} of {x['hours']} h transcoded ({x['pct']}%), "
                        f"mostly {x['top'].lower()}"
                        for x in rows
                    ]
    for title, key in (("Notes", "notes"), ("Errors", "errors")):
        if report.get(key):
            lines += ["", f"{title}:"] + [f"  - {x}" for x in report[key]]
    return "\n".join(lines)

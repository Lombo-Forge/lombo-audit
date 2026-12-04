"""Each check on Sonarr/Radarr/Jellyfin/plugin-shaped payloads. Pure: no server."""

from conftest import GB, movie
from lombo_audit import core

EN = core.Language("English", frozenset({"english", "eng", "en"}))


def nolang(**kw):
    return core.movie_findings([movie(**kw)], EN)["no_language"]


def test_a_healthy_movie_has_no_findings():
    assert core.movie_findings([movie()], EN) == {"no_language": [], "low_bitrate": [], "probe_failed": []}
    assert core.movie_findings([{"title": "No file yet"}], EN)["probe_failed"] == []


def test_a_file_without_media_info_is_a_failed_probe_and_not_judged_further():
    out = core.movie_findings([movie(media=False, size=1 * GB)], EN)
    assert [r["title"] for r in out["probe_failed"]] == ["Heat (1995)"]
    assert out["low_bitrate"] == []
    assert out["no_language"] == []
    empty = movie()
    empty["movieFile"]["mediaInfo"] = {"audioLanguages": "English"}
    assert core.probe_failed(empty["movieFile"])  # no codec or runtime at all


def test_sonarr_and_radarr_write_iso_codes_not_names():
    """Real servers write audioLanguages as 'eng/eng/spa' and subtitles as 'chi/eng/fre/kor'. Reading those as names
    once flagged almost every movie."""
    assert nolang(audio="eng", subs="") == []
    assert nolang(audio="eng/eng/spa", subs="") == []
    assert nolang(audio="jpn", subs="chi/eng/eng/fre/kor/spa/spa") == []  # subtitled anime
    assert nolang(audio="jpn", subs="fre/spa") != []
    assert nolang(audio="fre/spa", subs="") != []
    assert nolang(audio="und", subs="") == []
    assert nolang(audio="jpn/und", subs="") == []  # one unknown track: cannot judge
    assert core.langs("eng/eng//spa") == {"eng", "spa"}


def test_no_language_needs_no_audio_and_no_subtitles_in_it():
    assert nolang(audio="Japanese", subs="English") == []
    assert nolang(audio="Japanese", subs="") != []
    assert nolang(audio="French / English", subs="") == []
    assert nolang(audio="", subs="") == []  # unknown: never flag on a guess
    assert nolang(audio="Unknown", subs="") == []
    assert "no English subtitles" in nolang(audio="jpn", subs="")[0]["detail"]


def test_the_language_is_configurable():
    fr = core.Language("French", frozenset({"french", "fre", "fra", "fr"}))
    assert core.movie_findings([movie(audio="fre", subs="")], fr)["no_language"] == []
    out = core.movie_findings([movie(audio="eng", subs="spa")], fr)["no_language"]
    assert out
    assert "no French subtitles" in out[0]["detail"]


def test_low_bitrate_depends_on_the_picture_height_and_skips_short_things():
    low = core.movie_findings([movie(size=int(1.0 * GB), runtime=120)], EN)["low_bitrate"]  # ~1.1 Mbps at 1080p
    assert low
    assert "1080p" in low[0]["detail"]
    assert core.movie_findings([movie(size=int(1.0 * GB), runtime=120, res=720)], EN)["low_bitrate"] == []
    assert core.movie_findings([movie(size=int(3 * GB), runtime=120, res=2160)], EN)["low_bitrate"] != []
    assert core.movie_findings([movie(size=int(0.05 * GB), runtime=10)], EN)["low_bitrate"] == []  # a short clip


def test_the_height_falls_back_to_the_media_info_resolution():
    f = {"mediaInfo": {"resolution": "3840x2160"}}
    assert core.height_of(f) == 2160
    assert core.height_of({}) == 0


def test_a_tag_names_the_radarr_when_there_are_several():
    out = core.movie_findings([movie(media=False)], EN, "Radarr 4K")
    assert out["probe_failed"][0]["title"] == "Heat (1995) [Radarr 4K]"


def season(n, have, want, mon=True):
    return {"seasonNumber": n, "monitored": mon, "statistics": {"episodeFileCount": have, "episodeCount": want}}


def test_missing_episodes_only_for_monitored_seasons_with_some_files():
    series = [
        {
            "title": "Show A",
            "monitored": True,
            "seasons": [season(0, 0, 3), season(1, 10, 10), season(2, 6, 10), season(3, 0, 10), season(4, 3, 8, False)],
        },
        {"title": "Show B", "monitored": False, "seasons": [season(1, 1, 10)]},
    ]
    # not specials, not a season with no files (a request that never started), not unmonitored
    assert core.missing_episodes(series) == [{"title": "Show A", "detail": "Missing episodes: S02 6/10"}]


def test_many_gaps_are_cut_after_six():
    series = [{"title": "Long", "seasons": [season(n, 1, 5) for n in range(1, 9)]}]
    assert core.missing_episodes(series)[0]["detail"].endswith("S06 1/5 ...")


def test_a_season_that_is_still_downloading_is_not_a_gap():
    """A season 6/10 with four episodes downloading used to be flagged as missing."""
    series = [{"id": 5, "title": "Example", "monitored": True, "seasons": [season(1, 6, 10)]}]
    queue = [
        {"series": {"id": 5}, "episode": {"seasonNumber": 1, "episodeNumber": 3}},
        {"seriesId": 5, "episode": {"seasonNumber": 1}},
        {"seriesId": 5, "seasonNumber": 1},
    ]
    assert core.queued_seasons(queue) == {(5, 1)}
    assert core.missing_episodes(series, core.queued_seasons(queue)) == []
    assert core.missing_episodes(series, {(5, 2)}) != []
    assert core.missing_episodes(series) != []


def test_duplicates_ignore_a_4k_copy_beside_a_non_4k_one():
    def it(tmdb, path, t="Movie"):
        return {"Name": "Dune", "Type": t, "ProviderIds": {"Tmdb": tmdb}, "Path": path}

    ok = [it("1", "/media/movies/Dune/a.mkv"), it("1", "/media/movies-4k/Dune/a.mkv")]
    assert core.duplicates(ok) == []
    assert core.duplicates([it("1", "/m/Dune/a.mkv"), it("1", "/m/Dune/Dune.2160p.mkv")]) == []
    out = core.duplicates([*ok, it("1", "/media/movies/Dune (2021)/b.mkv")])
    assert len(out) == 1
    assert "2 copies" in out[0]["detail"]
    assert core.duplicates([{"Name": "x", "Type": "Movie", "ProviderIds": {}, "Path": "/a"}] * 2) == []  # cannot tell
    assert core.duplicates([it("1", "/m/a"), it("1", "/m/b", t="Series")]) == []  # a movie and a show are different


def test_series_files_give_one_summary_line_per_check():
    series = {"title": "Show", "runtime": 45}
    files = [
        {
            "size": 2 * GB,
            "quality": {"quality": {"resolution": 1080}},
            "mediaInfo": {"audioLanguages": "Japanese", "videoCodec": "h264", "runTime": "0:45:00", "subtitles": ""},
        },
        {
            "size": 2 * GB,
            "quality": {"quality": {"resolution": 1080}},
            "mediaInfo": {"audioLanguages": "English", "videoCodec": "h264", "runTime": "0:45:00"},
        },
        {"size": 1 * GB},
    ]
    out = core.series_files_findings(series, files, EN)
    assert out["no_language"][0]["detail"].startswith("1 of 3")
    assert out["probe_failed"][0]["detail"].startswith("1 of 3")
    assert out["low_bitrate"] == []
    files[1]["size"] = int(0.2 * GB)
    assert "lowest" in core.series_files_findings(series, files, EN)["low_bitrate"][0]["detail"]


def test_lists_are_capped_with_the_total_and_none_stays_none():
    rows = [{"title": f"T{i}", "detail": "d", "_sort": 1} for i in range(40)]
    s = core.shape({"missing": rows, "duplicates": None})
    assert s["missing"]["total"] == 40
    assert len(s["missing"]["rows"]) == core.SHOW
    assert "_sort" not in s["missing"]["rows"][0]
    assert s["duplicates"] is None


# --- transcodes, from the Playback Reporting plugin's PlaybackMethod (checked against the real plugin) ---


def test_classify_the_plugin_methods():
    assert core.classify("DirectPlay") == ("direct", None)
    assert core.classify("DirectStream") == ("stream", None)
    assert core.classify("Transcode (v:h264 a:aac)") == ("transcode", "video")
    assert core.classify("Transcode (v:direct a:aac)") == ("transcode", "audio")
    assert core.classify("Transcode (v:direct a:direct)") == ("stream", None)  # a remux: nothing converted
    assert core.classify("Transcode") == ("transcode", "video")  # no codecs: assume the costly kind
    assert core.classify(None) == ("direct", None)


def row(user="Sam", client="Example TV", method="Transcode (v:h264 a:aac)", seconds=3600.0, device="Living room"):
    return {"user": user, "client": client, "device": device, "method": method, "seconds": seconds}


def test_report_groups_by_app_and_person_with_hints():
    rows = [
        row(),  # 1 h video transcode on a TV app
        row(user="Alex", client="Jellyfin Web", method="DirectPlay", seconds=1800),
        row(client="Jellyfin Web", method="Transcode (v:direct a:aac)", seconds=1800),
        row(user="Alex", client="Jellyfin Web", method="DirectStream", seconds=1800),
    ]
    r = core.transcode_report(rows, 30)
    assert (r["hours"], r["transcode_hours"], r["stream_hours"], r["pct"]) == (2.5, 1.5, 0.5, 60)
    kinds = {k["name"]: k for k in r["kinds"]}
    assert kinds["Video converted"]["hours"] == 1.0
    assert "Maximum" in kinds["Video converted"]["hint"]
    assert kinds["Audio only"]["hours"] == 0.5
    assert r["clients"][0]["name"] == "Example TV"
    assert r["clients"][0]["pct"] == 100
    assert r["clients"][0]["top"] == "Video converted"
    assert r["clients"][0]["hint"]
    sam = next(p for p in r["people"] if p["name"] == "Sam")
    assert sam["transcode_hours"] == 1.5
    assert sam["top"] == "Video converted"
    assert next(p for p in r["people"] if p["name"] == "Alex")["pct"] == 0


def test_empty_data_and_a_few_seconds_are_not_a_row():
    assert core.transcode_report([], 7)["pct"] == 0
    r = core.transcode_report([row(seconds=30)], 7)
    assert r["clients"] == []
    assert r["people"] == []


def test_hostile_names_are_cut_and_flattened():
    r = core.transcode_report([row(user="<b>\n" + "n" * 200, client="C" * 300)], 7)
    assert len(r["people"][0]["name"]) <= core.MAX_FIELD
    assert "\n" not in r["people"][0]["name"]
    assert core.transcode_report([row(user=None)], 7)["people"][0]["name"] == "Unknown"


def test_render_says_not_checked_none_and_lists_rows():
    lists = {k: [] for k in core.LISTS}
    lists["missing"] = [{"title": f"Show {i}", "detail": "Missing episodes: S01 1/2"} for i in range(30)]
    lists["low_bitrate"] = None
    rep = {
        **core.shape(lists),
        "checked_at": "2026-12-04 10:00 UTC",
        "transcodes": core.transcode_report([row()], 30),
        "notes": ["a note"],
        "errors": ["Radarr 4K did not answer (HTTP 503)"],
    }
    text = core.render(rep, EN)
    assert "Library audit, 2026-12-04 10:00 UTC" in text
    assert "Missing episodes: 30 (first 25 shown)" in text
    assert "  - Show 0: Missing episodes: S01 1/2" in text
    assert "No English: none" in text
    assert "Low bitrate: not checked" in text
    assert "Transcodes, last 30 days" in text
    assert "Example TV: 1.0 of 1.0 h transcoded (100%), mostly video" in text
    assert "Notes:\n  - a note" in text
    assert "Errors:\n  - Radarr 4K did not answer (HTTP 503)" in text
    quiet = core.render({**rep, "transcodes": core.transcode_report([], 30), "notes": [], "errors": []}, EN)
    assert "Nothing played in this window." in quiet
    assert "Errors" not in quiet

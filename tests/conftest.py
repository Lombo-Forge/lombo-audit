"""Fake Jellyfin, Sonarr, Radarr and webhook on localhost, so tests need no real server. Each fake answers the
paths in its `routes` ({"GET /path": payload or (status, payload)}) and records every request."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

GB = 1024**3


class Fake:
    def __init__(self, auth_header: str, key: str, routes: dict):
        self.requests: list[dict] = []
        self.routes = routes
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, payload=None):
                if code == 204:
                    self.send_response(204)
                    self.end_headers()
                    return
                data = json.dumps(payload if payload is not None else {}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method):
                u = urlparse(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
                outer.requests.append(
                    {
                        "method": method,
                        "path": u.path,
                        "params": {k: v[0] for k, v in parse_qs(u.query).items()},
                        "body": json.loads(body) if body else None,
                    }
                )
                if u.path == "/System/Info/Public":
                    return self._reply(200, {"ServerName": "Fake", "Version": "0.0.0"})
                expect = f'MediaBrowser Token="{key}"' if auth_header == "Authorization" else key
                if auth_header and self.headers.get(auth_header) != expect:
                    return self._reply(401)
                got = outer.routes.get(f"{method} {u.path}")
                if callable(got):
                    got = got(outer.requests[-1])
                if got is None:
                    return self._reply(404)
                code, payload = got if isinstance(got, tuple) else (200, got)
                return self._reply(code, payload)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def posts(self, path=None):
        return [r for r in self.requests if r["method"] == "POST" and (path is None or r["path"] == path)]


def movie(
    title="Heat", size=9 * GB, runtime=170, res=1080, audio="English", subs="English / French", media=True, year=1995
):
    f = {
        "id": 1,
        "size": size,
        "quality": {"quality": {"name": "x", "resolution": res}},
        "languages": [{"name": audio.split(" / ")[0]}],
    }
    if media:
        f["mediaInfo"] = {
            "audioLanguages": audio,
            "audioCodec": "EAC3",
            "videoCodec": "x265",
            "resolution": "1920x800",
            "runTime": "2:50:00",
            "subtitles": subs,
        }
    return {"title": title, "year": year, "runtime": runtime, "movieFile": f}


def plugin_rows(rows):
    return {"colums": ["UserName", "ClientName", "DeviceName", "PlaybackMethod", "SUM(PlayDuration)"], "results": rows}


@pytest.fixture
def services():
    jf = Fake(
        "Authorization",
        "jf-key",
        {
            "GET /System/Info": {"ServerName": "Fake"},
            "GET /Items": {
                "Items": [
                    {"Name": "Dune", "Type": "Movie", "ProviderIds": {"Tmdb": "1"}, "Path": "/media/movies/Dune/a.mkv"},
                    {"Name": "Dune", "Type": "Movie", "ProviderIds": {"Tmdb": "1"}, "Path": "/media/movies/Dune/b.mkv"},
                ]
            },
            "POST /user_usage_stats/submit_custom_query": plugin_rows(
                [
                    ["Sam", "Example TV", "Living room", "Transcode (v:h264 a:aac)", "7200"],
                    ["Alex", "Jellyfin Web", "Firefox", "DirectPlay", "3600"],
                ]
            ),
        },
    )
    sonarr = Fake(
        "X-Api-Key",
        "sonarr-key",
        {
            "GET /api/v3/system/status": {"version": "4.0"},
            "GET /api/v3/series": [
                {
                    "id": 1,
                    "title": "Example Show",
                    "monitored": True,
                    "runtime": 45,
                    "seasons": [
                        {"seasonNumber": 1, "monitored": True, "statistics": {"episodeFileCount": 1, "episodeCount": 2}}
                    ],
                }
            ],
            "GET /api/v3/queue": {"records": [], "totalRecords": 0},
            "GET /api/v3/episodefile": [
                {
                    "size": 2 * GB,
                    "mediaInfo": {"audioLanguages": "jpn", "videoCodec": "h264", "runTime": "0:45:00"},
                    "quality": {"quality": {"resolution": 1080}},
                }
            ],
        },
    )
    radarr = Fake(
        "X-Api-Key",
        "radarr-key",
        {"GET /api/v3/system/status": {"version": "5.0"}, "GET /api/v3/movie": [movie(media=False)]},
    )
    radarr4k = Fake("X-Api-Key", "radarr4k-key", {"GET /api/v3/movie": (503, {})})
    hook = Fake("", "", {"POST /hook": (204, None)})
    yield {"jellyfin": jf, "sonarr": sonarr, "radarr": radarr, "radarr4k": radarr4k, "hook": hook}
    for f in (jf, sonarr, radarr, radarr4k, hook):
        f.server.shutdown()


@pytest.fixture
def env(services, tmp_path):
    s = services
    return {
        "LOMBO_AUDIT_JELLYFIN_URL": s["jellyfin"].url,
        "LOMBO_AUDIT_JELLYFIN_API_KEY": "jf-key",
        "LOMBO_AUDIT_SONARR_URL": s["sonarr"].url,
        "LOMBO_AUDIT_SONARR_API_KEY": "sonarr-key",
        "LOMBO_AUDIT_RADARR_URLS": f"{s['radarr'].url}, {s['radarr4k'].url}",
        "LOMBO_AUDIT_RADARR_API_KEYS": "radarr-key, radarr4k-key",
        "LOMBO_AUDIT_RADARR_NAMES": "Radarr, Radarr 4K",
        "LOMBO_AUDIT_WEBHOOK_URL": s["hook"].url + "/hook",
        "LOMBO_AUDIT_STATE_FILE": str(tmp_path / "last-run"),
    }

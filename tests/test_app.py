"""Settings, clients, the whole audit against fake services, and the commands."""

import json
import re
from pathlib import Path

import pytest

from lombo_audit import audit, cli, notify, state
from lombo_audit.cli import main
from lombo_audit.clients import Arr, Jellyfin
from lombo_audit.config import SETTINGS, ConfigError, from_env
from lombo_audit.core import Language
from lombo_audit.http import ApiError

EN = Language("English", frozenset({"english", "eng", "en"}))
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(audit, "PAUSE", 0)
    monkeypatch.setattr(notify, "PAUSE", 0)


# --- settings ---


def test_config_defaults_are_safe(env):
    cfg = from_env(env)
    assert cfg.dry_run is True
    assert cfg.interval_seconds == 7 * 86400
    assert cfg.transcode_days == 30
    assert cfg.language.name == "English"
    assert cfg.language.tokens == {"english", "eng", "en"}
    assert [r.name for r in cfg.radarrs] == ["Radarr", "Radarr 4K"]


def test_sonarr_and_radarr_are_optional_and_radarr_names_default():
    base = {"LOMBO_AUDIT_JELLYFIN_URL": "http://jf:8096", "LOMBO_AUDIT_JELLYFIN_API_KEY": "k"}
    cfg = from_env({**base, "LOMBO_AUDIT_SONARR_API_KEY": "changeme"})
    assert cfg.sonarr is None
    assert cfg.radarrs == ()
    two = from_env(
        {**base, "LOMBO_AUDIT_RADARR_URLS": "http://a:7878,http://b:7878", "LOMBO_AUDIT_RADARR_API_KEYS": "x,y"}
    )
    assert [r.name for r in two.radarrs] == ["Radarr", "Radarr 2"]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LOMBO_AUDIT_JELLYFIN_URL", "jellyfin:8096"),
        ("LOMBO_AUDIT_JELLYFIN_API_KEY", "changeme"),
        ("LOMBO_AUDIT_SONARR_API_KEY", ""),
        ("LOMBO_AUDIT_SONARR_URL", "sonarr"),
        ("LOMBO_AUDIT_RADARR_API_KEYS", "only-one"),
        ("LOMBO_AUDIT_RADARR_URLS", "http://a, ftp://b"),
        ("LOMBO_AUDIT_RADARR_NAMES", "Same, Same"),
        ("LOMBO_AUDIT_RADARR_NAMES", "One"),
        ("LOMBO_AUDIT_LANGUAGE", "eng/en"),
        ("LOMBO_AUDIT_LANGUAGE", "English,,en"),
        ("LOMBO_AUDIT_WEBHOOK_URL", "ftp://x"),
        ("LOMBO_AUDIT_INTERVAL_SECONDS", "600"),
        ("LOMBO_AUDIT_INTERVAL_SECONDS", "soon"),
        ("LOMBO_AUDIT_TRANSCODE_DAYS", "400"),
        ("LOMBO_AUDIT_DRY_RUN", "treu"),
    ],
)
def test_config_rejects_bad_values_and_names_the_setting(env, name, value):
    with pytest.raises(ConfigError, match=name):
        from_env({**env, name: value})


def test_every_setting_is_in_env_example_and_nothing_else():
    text = (ROOT / ".env.example").read_text()
    assert set(re.findall(r"^LOMBO_AUDIT_(\w+)=", text, re.M)) == set(SETTINGS)


# --- clients ---


def test_clients_send_their_keys_and_report_failures(services):
    jf = Jellyfin(services["jellyfin"].url, "jf-key")
    assert len(jf.titles()) == 2
    p = services["jellyfin"].requests[-1]["params"]
    assert p["CollapseBoxSetItems"] == "false"  # else a collection hides its members
    with pytest.raises(ApiError, match="HTTP 401") as e:
        Jellyfin(services["jellyfin"].url, "wrong").info()
    assert e.value.status == 401
    with pytest.raises(ApiError) as e:
        Jellyfin("http://127.0.0.1:1", "k", timeout=1).public_info()
    assert e.value.status is None
    assert Arr("Sonarr", services["sonarr"].url, "sonarr-key").queue() == []


def test_titles_and_queue_are_paged(services, monkeypatch):
    from lombo_audit import clients

    monkeypatch.setattr(clients, "ITEM_PAGE", 2)
    monkeypatch.setattr(clients, "QUEUE_PAGE", 1)
    full = services["jellyfin"].routes["GET /Items"]
    services["jellyfin"].routes["GET /Items"] = lambda req: (
        full if req["params"]["StartIndex"] == "0" else {"Items": []}
    )
    services["sonarr"].routes["GET /api/v3/queue"] = lambda req: {
        "records": [{"seriesId": 1}] if req["params"]["page"] == "1" else []
    }
    assert len(Jellyfin(services["jellyfin"].url, "jf-key").titles()) == 2  # a full page asks for the next one
    assert Arr("Sonarr", services["sonarr"].url, "sonarr-key").queue() == [{"seriesId": 1}]


def test_the_plugin_query_is_a_fixed_select_with_names(services):
    rows = Jellyfin(services["jellyfin"].url, "jf-key").playback("2026-11-05")
    body = services["jellyfin"].posts("/user_usage_stats/submit_custom_query")[0]["body"]
    assert body["ReplaceUserId"] is True
    assert body["CustomQueryString"].startswith("SELECT ")
    assert "DateCreated >= '2026-11-05'" in body["CustomQueryString"]
    assert rows[0] == {
        "user": "Sam",
        "client": "Example TV",
        "device": "Living room",
        "method": "Transcode (v:h264 a:aac)",
        "seconds": 7200.0,
    }
    with pytest.raises(ValueError, match="not a date"):
        Jellyfin(services["jellyfin"].url, "jf-key").playback("2026'; DROP")


def test_odd_plugin_rows_are_skipped(services):
    services["jellyfin"].routes["POST /user_usage_stats/submit_custom_query"] = {
        "results": [["a", "b"], ["u", "c", "d", "DirectPlay", "lots"], ["u", "c", "d", "DirectPlay", None]]
    }
    assert Jellyfin(services["jellyfin"].url, "jf-key").playback("2026-11-05") == [
        {"user": "u", "client": "c", "device": "d", "method": "DirectPlay", "seconds": 0.0}
    ]


# --- the whole audit ---


def collect(services, cfg_env):
    cfg = from_env(cfg_env)
    return audit.collect(
        Jellyfin(cfg.jellyfin.url, cfg.jellyfin.key),
        Arr("Sonarr", cfg.sonarr.url, cfg.sonarr.key) if cfg.sonarr else None,
        [Arr(r.name, r.url, r.key) for r in cfg.radarrs],
        cfg.language,
        "2026-11-05",
        30,
    )


def test_a_run_combines_every_source_and_only_reads(services, env):
    r = collect(services, env)
    assert r["probe_failed"]["total"] == 1
    assert r["probe_failed"]["rows"][0]["title"] == "Heat (1995) [Radarr]"
    assert r["no_language"]["total"] == 1
    assert r["missing"]["total"] == 1
    assert r["duplicates"]["total"] == 1
    assert r["transcodes"]["transcode_hours"] == 2.0
    assert r["errors"] == ["Radarr 4K did not answer (HTTP 503)"]  # one app down drops only its own checks
    for name, fake in services.items():
        methods = {(q["method"], q["path"]) for q in fake.requests}
        reads = {m for m, p in methods if p != "/user_usage_stats/submit_custom_query"}
        assert reads <= {"GET"}, name  # never writes


def test_services_that_are_not_set_are_not_checked_and_the_missing_plugin_is_a_note(services, env):
    services["jellyfin"].routes.pop("POST /user_usage_stats/submit_custom_query")
    bare = {k: v for k, v in env.items() if "SONARR" not in k and "RADARR" not in k}
    r = collect(services, bare)
    assert r["missing"] is None
    assert r["no_language"] is None
    assert r["duplicates"]["total"] == 1
    assert r["transcodes"] is None
    assert "Playback Reporting plugin is not installed" in r["notes"][0]
    assert r["errors"] == []


def test_sonarr_down_queue_down_and_one_show_failing(services, env):
    services["sonarr"].routes["GET /api/v3/queue"] = (500, {})
    r = collect(services, env)
    assert any("download queue" in e for e in r["errors"])
    assert r["missing"]["total"] == 1
    services["sonarr"].routes["GET /api/v3/episodefile"] = (500, {})
    r = collect(services, env)
    assert any("Could not read the files of Example Show" in e for e in r["errors"])
    services["sonarr"].routes["GET /api/v3/series"] = (502, {})
    services["jellyfin"].routes["GET /Items"] = (500, {})
    services["jellyfin"].routes["POST /user_usage_stats/submit_custom_query"] = (500, {})
    r = collect(services, env)
    assert "Sonarr did not answer (HTTP 502)" in r["errors"]
    assert "Jellyfin did not answer (HTTP 500)" in r["errors"]
    assert "Could not read the Playback Reporting plugin (HTTP 500)" in r["errors"]
    assert r["missing"] is None
    assert r["duplicates"] is None
    assert r["transcodes"] is None


def test_many_shows_failing_stop_early_and_the_show_cap_is_said(services, env, monkeypatch):
    services["sonarr"].routes["GET /api/v3/series"] = [{"id": i, "title": f"S{i}", "seasons": []} for i in range(15)]
    services["sonarr"].routes["GET /api/v3/episodefile"] = (500, {})
    monkeypatch.setattr(audit, "SERIES_CAP", 14)
    errs = collect(services, env)["errors"]
    assert sum("Could not read the files" in e for e in errs) == 10
    assert len(errs) == audit.MAX_ERRORS
    assert len(services["sonarr"].posts()) == 0
    assert sum(r["path"] == "/api/v3/episodefile" for r in services["sonarr"].requests) == 11  # stops after 11
    assert any("Only the first 14 of 15 shows" in e for e in errs)


def test_a_plugin_answer_that_is_not_json_is_an_error(services, env, monkeypatch):
    monkeypatch.setattr(Jellyfin, "playback", lambda self, since: (_ for _ in ()).throw(ValueError("bad")))
    assert "Could not read the Playback Reporting plugin (ValueError)" in collect(services, env)["errors"]


# --- commands ---


def test_doctor_passes_warns_and_fails(services, env, capsys):
    assert main(["doctor"], env) == 1  # the 4K Radarr has no status route in the fake
    out = capsys.readouterr().out
    assert "[ ok ] Sonarr: version 4.0" in out
    assert "[ ok ] Radarr: version 5.0" in out
    assert "[FAIL] Radarr 4K" in out
    assert "[ ok ] Playback Reporting plugin: answers" in out
    services["radarr4k"].routes["GET /api/v3/system/status"] = {"version": "5.1"}
    services["jellyfin"].routes.pop("POST /user_usage_stats/submit_custom_query")
    assert main(["doctor"], env) == 0
    assert "[WARN] Playback Reporting plugin: not installed" in capsys.readouterr().out
    bare = {k: v for k, v in env.items() if "SONARR" not in k and "RADARR" not in k and "WEBHOOK" not in k}
    assert main(["doctor"], {**bare, "LOMBO_AUDIT_JELLYFIN_API_KEY": "wrong"}) == 1
    out = capsys.readouterr().out
    assert "Jellyfin API key accepted: Jellyfin /System/Info: HTTP 401" in out
    assert "[FAIL] Playback Reporting plugin" in out
    assert "Sonarr: not set" in out
    assert "webhook: not set" in out


def test_bad_settings_exit_2(capsys):
    assert main(["plan"], {}) == 2
    assert "LOMBO_AUDIT_JELLYFIN_URL" in capsys.readouterr().err


def test_plan_prints_the_report_never_posts_or_writes(services, env, capsys):
    assert main(["plan"], {**env, "LOMBO_AUDIT_DRY_RUN": "false"}) == 0
    out = capsys.readouterr().out
    assert out.startswith("Library audit, ")
    assert "Probe failed: 1" in out
    assert "Example TV" in out
    assert services["hook"].posts() == []
    assert not Path(env["LOMBO_AUDIT_STATE_FILE"]).exists()


def test_run_is_quiet_while_dry_and_posts_when_live(services, env, capsys):
    assert main(["run"], env) == 0
    assert services["hook"].posts() == []
    assert Path(env["LOMBO_AUDIT_STATE_FILE"]).exists()
    assert main(["run"], {**env, "LOMBO_AUDIT_DRY_RUN": "false"}) == 0
    body = services["hook"].posts()[0]["body"]
    assert body["content"] == body["text"]
    assert "Missing episodes: 1" in body["content"]


def test_run_exits_1_when_the_webhook_fails(env, capsys):
    live = {**env, "LOMBO_AUDIT_DRY_RUN": "false", "LOMBO_AUDIT_WEBHOOK_URL": "http://127.0.0.1:1/hook"}
    assert main(["run"], live) == 1
    assert "webhook failed" in capsys.readouterr().err


def test_an_unwritable_state_file_is_a_warning(services, env, tmp_path, capsys):
    (tmp_path / "f").write_text("")
    assert main(["run"], {**env, "LOMBO_AUDIT_STATE_FILE": str(tmp_path / "f" / "last-run")}) == 0
    assert "A restart will send the report again" in capsys.readouterr().err


def test_run_writes_the_report_as_json_in_dry_run_too(services, env, tmp_path):
    out = tmp_path / "report.json"
    assert main(["run"], {**env, "LOMBO_AUDIT_REPORT_FILE": str(out)}) == 0
    rep = json.loads(out.read_text())
    assert rep["missing"]["total"] == 1
    assert rep["missing"]["rows"][0]["title"] == "Example Show"
    assert set(rep) >= {
        "checked_at",
        "checked_ts",
        "missing",
        "duplicates",
        "no_language",
        "low_bitrate",
        "probe_failed",
        "transcodes",
        "notes",
        "errors",
    }
    assert isinstance(rep["checked_ts"], int)
    assert services["hook"].posts() == []
    assert not (tmp_path / "report.json.tmp").exists()


def test_plan_never_writes_the_report_file(services, env, tmp_path):
    assert main(["plan"], {**env, "LOMBO_AUDIT_REPORT_FILE": str(tmp_path / "r.json")}) == 0
    assert not (tmp_path / "r.json").exists()


def test_an_unwritable_report_file_is_a_warning(services, env, tmp_path, capsys):
    assert main(["run"], {**env, "LOMBO_AUDIT_REPORT_FILE": str(tmp_path / "no" / "r.json")}) == 0
    assert "could not write" in capsys.readouterr().err
    assert Path(env["LOMBO_AUDIT_STATE_FILE"]).exists()


def test_run_now_file_asks_once(tmp_path, capsys):
    f = tmp_path / "run-now"
    assert not cli.asked_to_run("")
    assert not cli.asked_to_run(str(f))
    f.write_text("")
    assert cli.asked_to_run(str(f))
    assert not f.exists()
    assert not cli.asked_to_run(str(f))
    (tmp_path / "dir").mkdir()
    assert not cli.asked_to_run(str(tmp_path / "dir"))
    assert "Ignoring it" in capsys.readouterr().err


def test_loop_sends_once_per_interval_across_restarts(env, tmp_path):
    cfg = from_env(env)
    assert cli.due(cfg, 1_000_000)  # never ran
    state.save(cfg.state_file, 1_000_000)
    assert state.last_run(cfg.state_file) == 1_000_000
    assert not cli.due(cfg, 1_000_000 + 86400)
    assert cli.due(cfg, 1_000_000 + 7 * 86400)
    Path(cfg.state_file).write_text("garbage")
    assert state.last_run(cfg.state_file) is None


# --- webhook ---


def test_notify_splits_long_reports_under_the_limit(services):
    text = "\n".join(f"line {i} " + "x" * 90 for i in range(100))
    parts = notify.split(text)
    assert len(parts) > 1
    assert all(len(p) <= notify.LIMIT for p in parts)
    assert "\n".join(parts) == text
    many = notify.split("\n".join("y" * 1800 for _ in range(20)))
    assert len(many) == notify.MAX_PARTS
    assert "lombo-audit plan" in many[-1]
    assert notify.split("z" * 5000) == ["z" * notify.LIMIT]
    notify.send(services["hook"].url + "/hook", text)
    assert len(services["hook"].posts()) == len(parts)
    with pytest.raises(notify.NotifyError):
        notify.send("http://127.0.0.1:1/hook", "x", timeout=1)

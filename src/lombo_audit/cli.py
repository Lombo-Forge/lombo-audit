"""Command line: doctor, plan, run. Talks to the outside world; core.py judges.

lombo-audit doctor        check the settings and that every service answers; exit 1 on any failure
lombo-audit plan          print the report; sends and writes nothing, ever
lombo-audit run [--loop]  print the report and send it to the webhook (only when DRY_RUN=false);
                          --loop sends one a week (INTERVAL_SECONDS), remembered across restarts
"""

import argparse
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from . import __version__, audit, core, notify, state
from .clients import Arr, Jellyfin
from .config import Config, ConfigError, Service, from_env
from .http import ApiError

CHECK_EVERY = 3600  # --loop wakes this often to see whether a report is due


def _arr(s: Service) -> Arr:
    return Arr(s.name, s.url, s.key)


def _version(arr: Arr) -> Callable[[], str]:
    return lambda: f"version {arr.system_status().get('version')}"


def doctor(cfg: Config) -> int:
    jf = Jellyfin(cfg.jellyfin.url, cfg.jellyfin.key)
    ok = True

    def check(label: str, fn: Callable[[], str]) -> None:
        nonlocal ok
        try:
            print(f"[ ok ] {label}: {fn()}")
        except (ApiError, ValueError) as e:
            print(f"[FAIL] {label}: {e}")
            ok = False

    def reachable() -> str:
        info = jf.public_info()
        return f"{info.get('ServerName')} {info.get('Version')}"

    check("Jellyfin reachable", reachable)
    check("Jellyfin API key accepted", lambda: (jf.info(), "yes")[1])
    try:
        jf.playback(datetime.now(UTC).date().isoformat())
        print("[ ok ] Playback Reporting plugin: answers")
    except ApiError as e:
        if e.status == 404:
            print("[WARN] Playback Reporting plugin: not installed, so the transcode section is skipped")
        else:
            print(f"[FAIL] Playback Reporting plugin: {e}")
            ok = False
    services = ([cfg.sonarr] if cfg.sonarr else []) + list(cfg.radarrs)
    for s in services:
        check(s.name, _version(_arr(s)))
    if not cfg.sonarr:
        print("[ ok ] Sonarr: not set (missing episodes and episode checks are skipped)")
    if not cfg.radarrs:
        print("[ ok ] Radarr: not set (movie checks are skipped)")
    print(f"[ ok ] language: {cfg.language.name} ({', '.join(sorted(cfg.language.tokens))})")
    print(f"[ ok ] webhook: {'set' if cfg.webhook_url else 'not set (the report is only printed)'}")
    print(f"[ ok ] mode: {'dry run (nothing is sent)' if cfg.dry_run else 'LIVE (run sends the report)'}")
    return 0 if ok else 1


def report_text(cfg: Config, now: datetime) -> str:
    since = (now.date() - timedelta(days=cfg.transcode_days - 1)).isoformat()
    rep = audit.collect(
        Jellyfin(cfg.jellyfin.url, cfg.jellyfin.key),
        _arr(cfg.sonarr) if cfg.sonarr else None,
        [_arr(r) for r in cfg.radarrs],
        cfg.language,
        since,
        cfg.transcode_days,
    )
    rep["checked_at"] = now.strftime("%Y-%m-%d %H:%M UTC")
    return core.render(rep, cfg.language)


def plan(cfg: Config) -> int:
    print(report_text(cfg, datetime.now(UTC)))
    return 0


def run_once(cfg: Config) -> None:
    now = datetime.now(UTC)
    text = report_text(cfg, now)
    print(text, flush=True)
    if cfg.webhook_url and not cfg.dry_run:
        notify.send(cfg.webhook_url, text)
    try:
        state.save(cfg.state_file, now.timestamp())
    except OSError as e:
        print(f"[WARN] could not write {cfg.state_file}: {e}. A restart will send the report again.", file=sys.stderr)


def due(cfg: Config, now: float) -> bool:
    last = state.last_run(cfg.state_file)
    return last is None or now - last >= cfg.interval_seconds


def main(argv: list[str] | None = None, env: dict[str, str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lombo-audit", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("plan")
    run = sub.add_parser("run")
    run.add_argument("--loop", action="store_true")
    args = p.parse_args(argv)

    try:
        cfg = from_env(dict(os.environ) if env is None else env)
    except ConfigError as e:
        print(f"[FAIL] settings: {e}", file=sys.stderr)
        return 2

    if args.cmd == "doctor":
        return doctor(cfg)
    if args.cmd == "plan":
        return plan(cfg)
    if not args.loop:
        try:
            run_once(cfg)
        except notify.NotifyError as e:
            print(f"[FAIL] {e}", file=sys.stderr)
            return 1
        return 0
    while True:  # pragma: no cover - the loop body is run_once and due, tested on their own
        if due(cfg, time.time()):
            try:
                run_once(cfg)
            except notify.NotifyError as e:
                print(f"[FAIL] {e}", file=sys.stderr)  # a loop survives one bad round and tries again next hour
        time.sleep(CHECK_EVERY)

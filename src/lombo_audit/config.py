"""Settings, read once from environment variables (see .env.example).

Every setting has a LOMBO_AUDIT_ prefix so it never collides with another container's variables.
A bad value stops the app at start-up with a message that names the variable.
"""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlparse

from .core import Language

PREFIX = "LOMBO_AUDIT_"

# Every setting, so a test can keep .env.example in sync.
SETTINGS = (
    "JELLYFIN_URL",
    "JELLYFIN_API_KEY",
    "SONARR_URL",
    "SONARR_API_KEY",
    "RADARR_URLS",
    "RADARR_API_KEYS",
    "RADARR_NAMES",
    "LANGUAGE",
    "TRANSCODE_DAYS",
    "WEBHOOK_URL",
    "DRY_RUN",
    "INTERVAL_SECONDS",
    "STATE_FILE",
    "REPORT_FILE",
    "RUN_NOW_FILE",
)


class ConfigError(Exception):
    """A setting is missing or invalid. The message says which one and what to do."""


@dataclass(frozen=True)
class Service:
    name: str
    url: str
    key: str


@dataclass(frozen=True)
class Config:
    jellyfin: Service
    sonarr: Service | None
    radarrs: tuple[Service, ...]
    language: Language
    transcode_days: int
    webhook_url: str | None
    dry_run: bool
    interval_seconds: int
    state_file: str
    report_file: str  # empty: no JSON copy of the report
    run_now_file: str  # empty: --loop only runs on its interval


def _truthy(value: str, name: str) -> bool:
    """Strict on/off: a typo such as DRY_RUN=treu is an error, never a silent 'off'."""
    word = value.strip().lower()
    if word in {"1", "true", "yes", "on"}:
        return True
    if word in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{PREFIX}{name} must be true or false (got {value!r})")


def _url(name: str, url: str) -> str:
    url = url.rstrip("/")
    p = urlparse(url)
    if p.scheme not in {"http", "https"} or not p.netloc:
        raise ConfigError(f"{PREFIX}{name} must be a full URL such as http://jellyfin:8096 (got {url!r})")
    return url


def _key(name: str, key: str, where: str) -> str:
    if not key or key == "changeme":
        raise ConfigError(f"{PREFIX}{name} is not set. Find it in {where}.")
    return key


def _number(get: Callable[..., str], name: str, default: str, low: int, high: int | None = None) -> int:
    try:
        n = int(get(name, default))
    except ValueError:
        raise ConfigError(f"{PREFIX}{name} must be a whole number") from None
    if n < low or (high is not None and n > high):
        raise ConfigError(f"{PREFIX}{name} must be at least {low}" + (f" and at most {high}" if high else ""))
    return n


def _list(value: str) -> list[str]:
    return [x.strip() for x in value.split(",")] if value.strip() else []


def _radarrs(get: Callable[..., str]) -> tuple[Service, ...]:
    urls, keys, names = _list(get("RADARR_URLS")), _list(get("RADARR_API_KEYS")), _list(get("RADARR_NAMES"))
    if not urls and not keys:
        return ()
    if len(urls) != len(keys):
        raise ConfigError(
            f"{PREFIX}RADARR_URLS and {PREFIX}RADARR_API_KEYS must list the same number of entries, in the same order"
        )
    if names and len(names) != len(urls):
        raise ConfigError(f"{PREFIX}RADARR_NAMES must have one name per Radarr (or be empty)")
    names = names or ["Radarr"] + [f"Radarr {i}" for i in range(2, len(urls) + 1)]
    if any(not n for n in names) or len(set(names)) != len(names):
        raise ConfigError(f"{PREFIX}RADARR_NAMES must be different and not empty")
    return tuple(
        Service(n, _url("RADARR_URLS", u), _key("RADARR_API_KEYS", k, "Radarr: Settings > General"))
        for n, u, k in zip(names, urls, keys, strict=True)
    )


def _language(value: str) -> Language:
    words = _list(value)
    if not words or not all(words) or any(c in w for w in words for c in "/|"):
        raise ConfigError(f"{PREFIX}LANGUAGE must be a comma list such as English,eng,en (got {value!r})")
    return Language(words[0], frozenset(w.lower() for w in words))


def from_env(env: dict[str, str]) -> Config:
    def get(name: str, default: str = "") -> str:
        return (env.get(PREFIX + name) or default).strip()

    jellyfin = Service(
        "Jellyfin",
        _url("JELLYFIN_URL", get("JELLYFIN_URL")),
        _key("JELLYFIN_API_KEY", get("JELLYFIN_API_KEY"), "Jellyfin: Dashboard > API Keys"),
    )
    sonarr = None
    if get("SONARR_URL") or get("SONARR_API_KEY") not in {"", "changeme"}:
        sonarr = Service(
            "Sonarr",
            _url("SONARR_URL", get("SONARR_URL")),
            _key("SONARR_API_KEY", get("SONARR_API_KEY"), "Sonarr: Settings > General"),
        )

    webhook = get("WEBHOOK_URL") or None
    if webhook and urlparse(webhook).scheme not in {"http", "https"}:
        raise ConfigError(f"{PREFIX}WEBHOOK_URL must start with http:// or https:// (or be empty)")

    # Safe by default: nothing is sent until the person sets DRY_RUN=false.
    return Config(
        jellyfin=jellyfin,
        sonarr=sonarr,
        radarrs=_radarrs(get),
        language=_language(get("LANGUAGE", "English,eng,en")),
        transcode_days=_number(get, "TRANSCODE_DAYS", "30", 1, 365),
        webhook_url=webhook,
        dry_run=_truthy(get("DRY_RUN", "true"), "DRY_RUN"),
        interval_seconds=_number(get, "INTERVAL_SECONDS", "604800", 3600),
        state_file=get("STATE_FILE", "/data/last-run"),
        report_file=get("REPORT_FILE", ""),
        run_now_file=get("RUN_NOW_FILE", ""),
    )

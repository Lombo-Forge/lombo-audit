"""Alerts to any webhook. The body carries the text under both "content" (Discord) and "text"
(Slack and compatible), so either works. For ntfy, Gotify or email, point this at an Apprise
or similar bridge. No service is built in and no URL is ever hard-coded.

A long report is split at line ends into parts under LIMIT characters (Discord refuses more than 2000),
sent in order with a short pause, at most MAX_PARTS of them."""

import json
import time
import urllib.error
import urllib.request

LIMIT = 1900
MAX_PARTS = 10
PAUSE = 1.0


class NotifyError(Exception):
    """The webhook did not accept the message."""


def split(message: str, limit: int = LIMIT, max_parts: int = MAX_PARTS) -> list[str]:
    parts: list[str] = []
    cur = ""
    for line in message.splitlines():
        line = line[:limit]
        if cur and len(cur) + 1 + len(line) > limit:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    if len(parts) > max_parts:
        parts = [*parts[: max_parts - 1], "(The rest is cut. Run `lombo-audit plan` for the full report.)"]
    return parts


def send(url: str, message: str, timeout: float = 10) -> None:
    for i, part in enumerate(split(message)):
        if i:
            time.sleep(PAUSE)
        _post(url, part, timeout)


def _post(url: str, message: str, timeout: float) -> None:
    body = json.dumps({"content": message, "text": message}).encode()
    # S310 is silenced here and below: config.py only accepts http(s) URLs.
    req = urllib.request.Request(  # noqa: S310
        url, data=body, method="POST", headers={"Content-Type": "application/json", "User-Agent": "lombo-audit"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout):  # noqa: S310
            pass
    except (urllib.error.URLError, OSError) as e:
        raise NotifyError(f"webhook failed: {e}") from e

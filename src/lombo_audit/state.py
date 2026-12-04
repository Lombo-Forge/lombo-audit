"""When the last round finished, so `run --loop` sends one report a week even across restarts. One small text file."""

import os
from pathlib import Path


def last_run(path: str) -> float | None:
    try:
        return float(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


def save(path: str, when: float) -> None:
    """Written to a temporary name and renamed, so a reader never sees half a file."""
    tmp = Path(path + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(f"{when:.0f}\n")
    os.replace(tmp, path)

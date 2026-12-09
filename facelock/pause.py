"""Pause/snooze shared by the monitor, menu bar app and `pause.py` CLI via a tiny file."""
import time
from .config import DATA, PAUSE_FILE

FOREVER = "forever"


def pause_for(minutes: float) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    PAUSE_FILE.write_text(str(time.time() + minutes * 60))


def pause_forever() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    PAUSE_FILE.write_text(FOREVER)


def resume() -> None:
    PAUSE_FILE.unlink(missing_ok=True)


def remaining():
    """None = not paused, float('inf') = paused until resumed, else seconds left."""
    try:
        raw = PAUSE_FILE.read_text().strip()
    except FileNotFoundError:
        return None
    if raw == FOREVER:
        return float("inf")
    try:
        left = float(raw) - time.time()
    except ValueError:
        resume()
        return None
    if left <= 0:
        resume()
        return None
    return left


def fmt(left) -> str:
    if left is None:
        return "active"
    if left == float("inf"):
        return "paused until resumed"
    m, s = divmod(int(left), 60)
    return f"paused, {m}:{s:02d} left"

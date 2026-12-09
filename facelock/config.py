"""Settings + paths. Everything lives under ./data (never leaves the laptop)."""
import json
import os
import sys
from dataclasses import dataclass, asdict, fields
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)          # True inside the standalone (PyInstaller) app
if FROZEN:
    # Bundle is read-only: models ship inside it, user data lives in Application Support.
    ROOT = Path(os.environ.get("NYL_HOME") or Path.home() / "Library" / "Application Support" / "NotYouLocked")
    MODELS = Path(sys._MEIPASS) / "models"
    ASSETS = Path(sys._MEIPASS) / "assets"
else:
    ROOT = Path(__file__).resolve().parent.parent
    MODELS = ROOT / "models"
    ASSETS = ROOT / "assets"
DATA = ROOT / "data"
INTRUDERS = DATA / "intruders"
OWNER_FILE = DATA / "owner.npy"
CONFIG_FILE = DATA / "config.json"
EVENTS_FILE = DATA / "events.jsonl"
REPORT_FILE = DATA / "report.html"
PAUSE_FILE = DATA / "pause_until"


@dataclass
class Config:
    owner_name: str = "Owner"
    camera_index: int = 0
    interval_s: float = 0.5          # seconds between webcam checks
    match_threshold: float = 0.40    # cosine similarity; higher = stricter
    min_face_px: int = 60            # ignore tiny faces (far away / posters)
    stranger_grace_s: float = 3.0    # stranger must be seen this long before lock
    away_grace_s: float = 8.0        # nobody (or non-owner) this long -> walk-away lock
    shoulder_grace_s: float = 1.0    # second face behind owner this long -> alert
    shoulder_action: str = "blur"    # blur | warn | lock
    lock_on_away: bool = True
    voice: bool = True

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        if CONFIG_FILE.exists():
            raw = json.loads(CONFIG_FILE.read_text())
            names = {f.name for f in fields(cls)}
            for k, v in raw.items():
                if k in names:
                    setattr(cfg, k, v)
        return cfg

    def save(self) -> None:
        DATA.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(asdict(self), indent=2))

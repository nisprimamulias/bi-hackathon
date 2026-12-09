"""Intruder snapshots, event log, and the 'while you were away' HTML report."""
import html
import json
import time
from datetime import datetime
import cv2
from .config import DATA, INTRUDERS, EVENTS_FILE, REPORT_FILE


def log_event(kind: str, frame=None, note: str = "") -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    INTRUDERS.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    ev = {"ts": now.isoformat(timespec="seconds"), "kind": kind, "note": note,
          "photo": None, "seen": False}
    if frame is not None:
        name = f"{kind}_{now:%Y%m%d_%H%M%S}.jpg"
        cv2.imwrite(str(INTRUDERS / name), frame)
        ev["photo"] = f"intruders/{name}"
    with open(EVENTS_FILE, "a") as f:
        f.write(json.dumps(ev) + "\n")
    return ev


def read_events() -> list:
    if not EVENTS_FILE.exists():
        return []
    return [json.loads(l) for l in EVENTS_FILE.read_text().splitlines() if l.strip()]


def unseen_events() -> list:
    return [e for e in read_events() if not e.get("seen")]


def mark_all_seen() -> None:
    evs = read_events()
    for e in evs:
        e["seen"] = True
    EVENTS_FILE.write_text("".join(json.dumps(e) + "\n" for e in evs))


TITLES = {
    "intruder": "Someone tried to use your laptop",
    "away": "You walked away - screen locked",
    "shoulder": "Someone was looking over your shoulder",
}


def build_report(owner_name: str) -> str:
    evs = list(reversed(read_events()))[:50]
    cards = []
    for e in evs:
        t = datetime.fromisoformat(e["ts"])
        img = f'<img src="{html.escape(e["photo"])}">' if e.get("photo") else ""
        new = '<span class="new">NEW</span>' if not e.get("seen") else ""
        cards.append(
            f'<div class="card">{img}<div><h3>{html.escape(TITLES.get(e["kind"], e["kind"]))} {new}</h3>'
            f'<p>{t:%A %H:%M:%S}</p><p class="n">{html.escape(e.get("note", ""))}</p></div></div>')
    body = "\n".join(cards) or "<p>All quiet. Nobody tried anything.</p>"
    page = f"""<!doctype html><meta charset=utf-8><title>IRIS</title>
<style>body{{font-family:-apple-system,sans-serif;background:#111;color:#eee;max-width:760px;margin:30px auto}}
.card{{display:flex;gap:16px;background:#1c1c1e;border-radius:12px;padding:14px;margin:12px 0}}
img{{width:240px;border-radius:8px}}h3{{margin:0 0 6px}}.n{{color:#999}}
.new{{background:#e5484d;border-radius:6px;padding:2px 8px;font-size:12px}}</style>
<h1>Welcome back, {html.escape(owner_name)}</h1>{body}"""
    REPORT_FILE.write_text(page)
    return str(REPORT_FILE)

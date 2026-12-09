# IRIS: Identity Recognition & Intrusion Shield

*Not you? Locked.*

Webcam face check for macOS. If the person at the keyboard isn't the owner (or nobody is there), the screen locks.
Everything runs locally (OpenCV YuNet + SFace); no face data leaves the laptop.

## Setup (once)
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python enroll.py "Prima"        # 10 webcam samples, saved to data/owner.npy
```
Allow camera access for your terminal when macOS asks (System Settings > Privacy & Security > Camera).

## Run
```bash
.venv/bin/python run.py --debug --dry-run   # tune: prints what it sees, never locks
.venv/bin/python run.py                     # real thing
.venv/bin/python menubar.py                 # menu bar app (pause, report, blur overlay)
```

## Features
| Feature | How |
|---|---|
| Intruder lock | non-owner face seen ~3 s while owner absent -> says "Nice try, you're not X", locks |
| Intruder snapshot | photo saved to `data/intruders/`; report opens when you unlock |
| Walk-away lock | owner not seen for 8 s -> lock |
| Shoulder-surfer | owner + second face for 2 s -> warning, voice, and (menu bar app) full-screen blur |
| Welcome back | after unlock: "Someone tried to use your laptop at 14:32" + `data/report.html` |

Tune in `data/config.json`: `match_threshold` (0.40; raise if strangers pass, lower if you get locked out),
`stranger_grace_s`, `away_grace_s`, `shoulder_action` (`blur`/`warn`/`lock`), `voice`.

## Launch like a normal app
```bash
.venv/bin/python make_app.py      # builds "IRIS.app" (re-run after changing code)
```
Double-click **IRIS.app** (or drag it to /Applications or the Dock). An eye-in-shield icon appears in the menu bar:
Pause protection, Resume now, Show intruder report, Quit. Opening it twice is harmless (second launch exits).
- First launch asks for camera access: click Allow.
- To start at login: System Settings > General > Login Items > "+" > pick the app.
- The app runs from `~/Library/Application Support/NotYouLocked` (macOS blocks apps from reading ~/Documents),
  so its photos, settings, `app.log` and intruder snapshots live there. To pause from a terminal while the app runs:
  `"$HOME/Library/Application Support/NotYouLocked/.venv/bin/python" "$HOME/Library/Application Support/NotYouLocked/pause.py" 15`

## Share with people who don't use a terminal (standalone app)
```bash
.venv/bin/pip install pyinstaller
.venv/bin/python build_standalone.py      # -> dist/IRIS.dmg (Apple Silicon, ~74 MB)
```
Send the DMG (USB stick / shared folder avoids the macOS download warning). The receiver drags the app to Applications and
opens it; a setup window registers their face. The DMG is not committed to git (`dist/` is ignored). Contains no personal data.

## Pause (e.g. screen-sharing with your boss)
Menu bar app: **Pause protection** > 5 / 15 / 30 min, 1 hour, or until resumed. **Resume now** to end it early.
Command line (works with `run.py`): `.venv/bin/python pause.py 15`, `pause.py forever`, `pause.py off`, `pause.py status`.
While paused the camera is released (light off). It turns itself back on when the time is up and shows "Protection is back on".

## Notes / limits
- macOS can't be unlocked programmatically; "unlock flow" = you use Touch ID/password, then the report shows.
- Locking uses the private `SACLockScreenImmediate` call (falls back to `pmset displaysleepnow`).
- A printed photo of the owner can fool this. Next step: blink / liveness check.
- Tests: `.venv/bin/python -m pytest tests`

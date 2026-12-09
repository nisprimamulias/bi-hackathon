"""Menu bar app: .venv/bin/python menubar.py   (the standalone app starts here too)"""
import os
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")   # we request access ourselves (main thread)
import plistlib
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
import rumps
from facelock import pause, store
from facelock.config import Config, ROOT, FROZEN, OWNER_FILE, ASSETS
from facelock.monitor import Monitor
from facelock import actions

LOGIN_PLIST = Path.home() / "Library" / "LaunchAgents" / "local.notyoulocked.plist"

SENSITIVITY = [("Relaxed (fewer false locks)", 0.35), ("Normal", 0.40), ("Strict (harder to fool)", 0.45)]
AWAY = [("Off", None), ("After 3 seconds", 3.0), ("After 5 seconds", 5.0),
        ("After 10 seconds", 10.0), ("After 30 seconds", 30.0)]
SECOND_PERSON = [("Blur screen and warn", "blur"), ("Warn only", "warn"), ("Lock immediately", "lock")]


def enroll_command():
    return [sys.executable, "--enroll"] if FROZEN else [sys.executable, "-m", "facelock.enroll_gui"]


def run_enroll() -> int:
    return subprocess.run(enroll_command(), cwd=str(ROOT) if ROOT.exists() else None).returncode


def app_bundle():
    if FROZEN:
        return Path(sys.executable).resolve().parents[2]
    p = ROOT / "IRIS.app"
    return p if p.exists() else None


class App(rumps.App):
    def __init__(self):
        icon = ASSETS / "menubar.png"
        self.has_icon = icon.exists()
        if self.has_icon:                       # template image: macOS tints it for light/dark menu bars
            super().__init__("IRIS", icon=str(icon), template=True, quit_button=None)
        else:
            super().__init__("IRIS", quit_button=None)
        self.cfg = Config.load()
        self.q = queue.Queue()
        self.alarm = False
        self.idle_title = "" if self.has_icon else "🔒"
        self.shown = self.idle_title
        self.title = self.idle_title
        self.was_paused_ui = None
        self.status_item = rumps.MenuItem("Status: starting")
        self.pause_menu = rumps.MenuItem("Pause protection")
        for label, mins in [("5 minutes", 5), ("15 minutes", 15), ("30 minutes", 30), ("1 hour", 60)]:
            self.pause_menu.add(rumps.MenuItem(label, callback=lambda _, m=mins: pause.pause_for(m)))
        self.pause_menu.add(rumps.MenuItem("Until I resume", callback=lambda _: pause.pause_forever()))
        self.resume_item = rumps.MenuItem("Resume now", callback=lambda _: pause.resume())
        self.menu = [self.status_item, self.pause_menu, self.resume_item, None,
                     rumps.MenuItem("Re-enroll my face…", callback=self.reenroll),
                     self.build_settings(),
                     rumps.MenuItem("Show intruder report", callback=self.report),
                     None, rumps.MenuItem("Quit", callback=self.quit_app)]
        self.mon = Monitor(self.cfg, on_status=lambda s: self.q.put(("status", s)))
        threading.Thread(target=self.mon.run, daemon=True).start()
        self.pump = rumps.Timer(self.drain, 0.3)   # UI work must happen on the main thread
        self.pump.start()
        self.ticker = rumps.Timer(self.tick, 1)
        self.ticker.start()

    # -- settings menu -----------------------------------------------------
    def radio(self, title, options, current, apply):
        parent = rumps.MenuItem(title)
        items = []
        for i, (label, val) in enumerate(options):
            item = rumps.MenuItem(label)
            item.state = 1 if i == current else 0

            def cb(_, i=i, val=val):
                for j, it in enumerate(items):
                    it.state = 1 if j == i else 0
                apply(val)
                self.cfg.save()
            item.set_callback(cb)
            items.append(item)
            parent.add(item)
        return parent

    def build_settings(self):
        c = self.cfg
        sens = min(range(len(SENSITIVITY)), key=lambda i: abs(SENSITIVITY[i][1] - c.match_threshold))
        away = 0 if not c.lock_on_away else min(range(1, len(AWAY)), key=lambda i: abs(AWAY[i][1] - c.away_grace_s))
        second = next((i for i, (_, v) in enumerate(SECOND_PERSON) if v == c.shoulder_action), 0)

        def set_sens(v):
            c.match_threshold = v

        def set_away(v):
            c.lock_on_away = v is not None
            if v is not None:
                c.away_grace_s = v

        def set_second(v):
            c.shoulder_action = v

        menu = rumps.MenuItem("Settings")
        menu.add(self.radio("Face matching", SENSITIVITY, sens, set_sens))
        menu.add(self.radio("Lock when I walk away", AWAY, away, set_away))
        menu.add(self.radio("When a second person appears", SECOND_PERSON, second, set_second))
        voice = rumps.MenuItem("Voice warnings")
        voice.state = 1 if c.voice else 0
        voice.set_callback(self.toggle_voice)
        login = rumps.MenuItem("Open at login")
        login.state = 1 if LOGIN_PLIST.exists() else 0
        login.set_callback(self.toggle_login)
        menu.add(voice)
        menu.add(login)
        return menu

    def toggle_voice(self, sender):
        self.cfg.voice = not self.cfg.voice
        sender.state = 1 if self.cfg.voice else 0
        self.cfg.save()

    def toggle_login(self, sender):
        if LOGIN_PLIST.exists():
            LOGIN_PLIST.unlink()
            sender.state = 0
            return
        bundle = app_bundle()
        if bundle is None:
            actions.notify("IRIS", "Build the app first (make_app.py), then turn this on")
            return
        LOGIN_PLIST.parent.mkdir(parents=True, exist_ok=True)
        with open(LOGIN_PLIST, "wb") as f:
            plistlib.dump({"Label": "local.notyoulocked", "RunAtLoad": True,
                           "ProgramArguments": ["/usr/bin/open", "-a", str(bundle)]}, f)
        sender.state = 1

    # -- actions ------------------------------------------------------------
    def reenroll(self, _):
        threading.Thread(target=self._reenroll, daemon=True).start()

    def _reenroll(self):
        pause.pause_for(30)            # releases the camera so the enrolment window can use it
        time.sleep(2.5)
        try:
            if run_enroll() == 0:
                self.mon.reload_owner()
        finally:
            pause.resume()

    def drain(self, _):
        while not self.q.empty():
            kind, val = self.q.get()
            if kind == "status":
                self.status_item.title = f"Status: {val}"
                if val != getattr(self, "_last_status", None):
                    self._last_status = val
                    print(f"[{time.strftime('%H:%M:%S')}] status: {val}", flush=True)
                self.alarm = "INTRUDER" in val or "surfer" in val

    def tick(self, _):
        """Runs every second on the main thread: keeps the menu bar icon in sync."""
        left = pause.remaining()
        if left is None:
            icon = "🚨" if self.alarm else self.idle_title
        elif left == float("inf"):
            icon = "⏸"
        else:
            icon = f"⏸ {int(left // 60) + 1}m"
        if icon != self.shown:
            self.shown = icon
            self.title = icon
        paused = left is not None
        if paused != self.was_paused_ui:
            self.was_paused_ui = paused
            self.resume_item.set_callback((lambda _: pause.resume()) if paused else None)

    def report(self, _):
        actions.open_file(store.build_report(self.cfg.owner_name))

    def quit_app(self, _):
        self.mon.stop.set()
        rumps.quit_application()


def single_instance():
    """Only one monitor may own the camera. Returns the lock handle, or exits."""
    import fcntl
    from facelock.config import DATA
    DATA.mkdir(parents=True, exist_ok=True)
    fh = open(DATA / "app.lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        actions.notify("IRIS", "Already running - look for the lock icon in the menu bar")
        sys.exit(0)
    return fh


def run():
    _lock = single_instance()   # keep a reference so the lock lives as long as the app
    if not OWNER_FILE.exists():                      # first launch: friendly setup window
        if run_enroll() != 0 or not OWNER_FILE.exists():
            sys.exit(0)
    from facelock.camera_auth import ensure_camera_access
    if not ensure_camera_access():
        actions.notify("IRIS", "Camera access is off. Enable it in System Settings > Privacy & Security > Camera")
        print("Camera access denied", file=sys.stderr)
        sys.exit(1)
    App().run()


if __name__ == "__main__":
    run()

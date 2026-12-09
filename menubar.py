"""Menu bar app: .venv/bin/python menubar.py"""
import os
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")   # we request access ourselves (main thread)
import queue
import subprocess
import sys
import threading
import time
import rumps
from facelock import pause, store
from facelock.config import Config, ROOT
from facelock.monitor import Monitor
from facelock import actions


class App(rumps.App):
    def __init__(self):
        super().__init__("🔒", quit_button=None)
        self.cfg = Config.load()
        self.q = queue.Queue()
        self.alarm = False
        self.shown = "🔒"
        self.title = "🔒"
        self.was_paused_ui = None
        self.status_item = rumps.MenuItem("Status: starting")
        self.pause_menu = rumps.MenuItem("Pause protection")
        for label, mins in [("5 minutes", 5), ("15 minutes", 15), ("30 minutes", 30), ("1 hour", 60)]:
            self.pause_menu.add(rumps.MenuItem(label, callback=lambda _, m=mins: pause.pause_for(m)))
        self.pause_menu.add(rumps.MenuItem("Until I resume", callback=lambda _: pause.pause_forever()))
        self.resume_item = rumps.MenuItem("Resume now", callback=lambda _: pause.resume())
        self.menu = [self.status_item, self.pause_menu, self.resume_item,
                     rumps.MenuItem("Show intruder report", callback=self.report),
                     None, rumps.MenuItem("Quit", callback=self.quit_app)]
        self.mon = Monitor(self.cfg, on_status=lambda s: self.q.put(("status", s)))
        threading.Thread(target=self.mon.run, daemon=True).start()
        self.pump = rumps.Timer(self.drain, 0.3)   # UI work must happen on the main thread
        self.pump.start()
        self.ticker = rumps.Timer(self.tick, 1)
        self.ticker.start()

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
            icon = "🚨" if self.alarm else "🔒"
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
    DATA.mkdir(exist_ok=True)
    fh = open(DATA / "app.lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        actions.notify("Not You? Locked.", "Already running - look for the lock icon in the menu bar")
        sys.exit(0)
    return fh


if __name__ == "__main__":
    _lock = single_instance()   # keep a reference so the lock lives as long as the app
    from facelock.camera_auth import ensure_camera_access
    if not ensure_camera_access():
        actions.notify("Not You? Locked.", "Camera access is off. Enable it in System Settings > Privacy & Security > Camera")
        print("Camera access denied", file=sys.stderr)
        sys.exit(1)
    App().run()

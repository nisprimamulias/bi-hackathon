"""Menu bar app: .venv/bin/python menubar.py"""
import queue
import subprocess
import sys
import threading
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
                if "INTRUDER" in val or "surfer" in val:
                    self.title = "🚨"

    def tick(self, _):
        left = pause.remaining()
        if left is None:
            if self.title == "⏸" or self.title.startswith("⏸ "):
                self.title = "🔒"
        elif left == float("inf"):
            self.title = "⏸"
        else:
            self.title = f"⏸ {int(left // 60) + 1}m"
        self.resume_item.set_callback(None if left is None else (lambda _: pause.resume()))

    def report(self, _):
        actions.open_file(store.build_report(self.cfg.owner_name))

    def quit_app(self, _):
        self.mon.stop.set()
        rumps.quit_application()


if __name__ == "__main__":
    App().run()

"""Main loop: watch the webcam, decide with Guard, act with macOS actions."""
import threading
import time
import cv2
import numpy as np
from . import actions, pause, store
from .config import Config, OWNER_FILE
from .engine import FaceEngine
from .guard import Guard, classify, LOCK_INTRUDER, LOCK_AWAY, SHOULDER_START, SHOULDER_END


class Monitor:
    def __init__(self, cfg: Config, on_status=None, debug=False):
        self.cfg = cfg
        self.on_status = on_status or (lambda s: None)
        self.alert = actions.Alert()
        self.debug = debug
        self.stop = threading.Event()
        if not OWNER_FILE.exists():
            raise SystemExit("No owner enrolled yet. Run: .venv/bin/python enroll.py")
        self.owner_feats = np.load(OWNER_FILE)
        self.engine = FaceEngine(cfg)
        self.guard = Guard(cfg)
        self.cap = None
        self.cooldown_until = 0.0
        self.was_locked = False
        self.was_paused = False

    def reload_owner(self):
        """Pick up a new enrolment (and name) without restarting."""
        self.owner_feats = np.load(OWNER_FILE)
        self.cfg.owner_name = Config.load().owner_name
        self.guard.reset()

    # -- helpers ---------------------------------------------------------
    def _open(self):
        self.cap = cv2.VideoCapture(self.cfg.camera_index)
        if not self.cap.isOpened():
            raise SystemExit("Cannot open camera. Allow camera access for your terminal in "
                             "System Settings > Privacy & Security > Camera.")

    def _read(self):
        self.cap.grab()                       # drop the stale buffered frame
        ok, frame = self.cap.read()
        return frame if ok else None

    def _say(self, text):
        if self.cfg.voice:
            actions.say(text)

    def _lock(self):
        actions.lock_screen()
        self.alert.hide()
        self.guard.reset()
        self.cooldown_until = time.time() + 10
        self.was_locked = True

    # -- event handling --------------------------------------------------
    def _handle(self, ev, frame, obs):
        name = self.cfg.owner_name
        if ev == LOCK_INTRUDER:
            self.on_status("INTRUDER - locking")
            store.log_event("intruder", frame, f"Best match to {name}: {obs.owner_score:.2f}")
            self._say(f"Nice try, you're not {name}")
            self._lock()
        elif ev == LOCK_AWAY:
            self.on_status("Away - locking")
            store.log_event("away", None, "Owner left the desk")
            self._lock()
        elif ev == SHOULDER_START:
            self.on_status("Shoulder surfer!")
            act = self.cfg.shoulder_action
            if act == "lock":
                store.log_event("shoulder", frame, "A second face appeared behind you")
                self._say("Someone is watching your screen")
                self._lock()
            else:
                self.alert.show("SOMEONE IS LOOKING AT YOUR SCREEN", blur=(act == "blur"))  # first: no lag
                store.log_event("shoulder", frame, "A second face appeared behind you")
                if self.cfg.voice:
                    actions.say("Someone is looking at your screen", background=True)
        elif ev == SHOULDER_END:
            self.on_status("Owner OK")
            self.alert.hide()

    def _welcome_back(self):
        events = store.unseen_events()
        if not events:
            return
        path = store.build_report(self.cfg.owner_name)
        store.mark_all_seen()
        intr = [e for e in events if e["kind"] == "intruder"]
        if intr:
            t = intr[-1]["ts"][11:16]
            actions.notify("IRIS", f"Someone tried to use your laptop at {t}")
            self._say(f"Welcome back. Someone tried to use your laptop at {t}")
        actions.open_file(path)

    # -- main loop -------------------------------------------------------
    def run(self):
        self._open()
        print(f"Watching for {self.cfg.owner_name}. Ctrl+C to quit.")
        self.on_status("Watching")
        try:
            while not self.stop.is_set():
                left = pause.remaining()
                if left is not None:                  # snoozed: camera off, nothing watched
                    if not self.was_paused:
                        self.was_paused = True
                        self.alert.hide()
                        if self.cap:
                            self.cap.release()
                            self.cap = None
                        self.guard.reset()
                    self.on_status(pause.fmt(left).capitalize())
                    self.stop.wait(1.0)
                    continue
                if self.was_paused:                   # snooze ended
                    self.was_paused = False
                    self._open()
                    self.guard.reset()
                    self.on_status("Watching")
                    actions.notify("IRIS", "Protection is back on")
                if actions.is_locked():
                    self.was_locked = True
                    self.on_status("Locked")
                    self.stop.wait(1.0)
                    continue
                if self.was_locked:               # just unlocked
                    self.was_locked = False
                    self.guard.reset()
                    self.on_status("Owner OK")
                    self._welcome_back()
                frame = self._read()
                if frame is None:
                    self.stop.wait(self.cfg.interval_s)
                    continue
                obs = self.engine.observe(frame, self.owner_feats)
                state = classify(obs.owner, len(obs.strangers))
                if self.debug:
                    print(f"{state.value:9s} faces={obs.n_faces} owner_score={obs.owner_score:.2f} "
                          f"strangers={len(obs.strangers)}")
                if time.time() < self.cooldown_until:
                    self.stop.wait(self.cfg.interval_s)
                    continue
                if state.value == "owner":
                    self.on_status("Owner OK")
                for ev in self.guard.update(state, time.time()):
                    self._handle(ev, frame, obs)
                self.stop.wait(self.cfg.interval_s)
        finally:
            self.alert.hide()
            if self.cap:
                self.cap.release()

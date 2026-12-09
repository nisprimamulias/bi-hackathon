"""Pure decision logic (no camera, no macOS calls) so it is easy to test.

Feed it one State per webcam check; it returns events to act on.
"""
from collections import deque
from enum import Enum


class State(Enum):
    OWNER = "owner"            # only the owner is visible
    WATCHER = "watcher"        # owner + someone else (shoulder surfer)
    STRANGER = "stranger"      # someone who is not the owner, owner absent
    NOBODY = "nobody"          # nobody visible


def classify(owner: bool, strangers: int) -> State:
    if owner:
        return State.WATCHER if strangers else State.OWNER
    return State.STRANGER if strangers else State.NOBODY


LOCK_INTRUDER = "lock_intruder"
LOCK_AWAY = "lock_away"
SHOULDER_START = "shoulder_start"
SHOULDER_END = "shoulder_end"


class Guard:
    def __init__(self, cfg, interval=None):
        self.cfg = cfg
        self.tol = (interval or cfg.interval_s) * 2.5   # allow startup/sampling slack
        self.samples = deque()      # (t, State)
        self.shoulder_active = False

    def reset(self):
        self.samples.clear()
        self.shoulder_active = False

    def _window(self, now, secs):
        """Samples in the last `secs`, or None if we have not watched that long yet."""
        if not self.samples or self.samples[0][0] > now - secs + self.tol:
            return None
        return [s for t, s in self.samples if t >= now - secs]

    def update(self, state: State, now: float) -> list:
        self.samples.append((now, state))
        horizon = max(self.cfg.away_grace_s, self.cfg.stranger_grace_s, 10) + 2
        while self.samples and self.samples[0][0] < now - horizon:
            self.samples.popleft()

        events = []
        c = self.cfg

        # 1) Intruder: owner absent and a stranger mostly visible for the grace period
        w = self._window(now, c.stranger_grace_s)
        if w and State.OWNER not in w and State.WATCHER not in w:
            if w.count(State.STRANGER) / len(w) >= 0.6:
                events.append(LOCK_INTRUDER)

        # 2) Walk-away: owner not seen for the whole away window
        if not events and c.lock_on_away:
            w = self._window(now, c.away_grace_s)
            if w and State.OWNER not in w and State.WATCHER not in w:
                events.append(LOCK_AWAY)

        # 3) Shoulder surfer
        w = self._window(now, c.shoulder_grace_s)
        if not self.shoulder_active and w and len(w) >= 2 and w.count(State.WATCHER) / len(w) >= 0.8:
            self.shoulder_active = True
            events.append(SHOULDER_START)
        elif self.shoulder_active:
            w = self._window(now, c.shoulder_grace_s)
            if w is not None and State.WATCHER not in w:
                self.shoulder_active = False
                events.append(SHOULDER_END)

        if LOCK_INTRUDER in events or LOCK_AWAY in events:
            self.reset()
        return events

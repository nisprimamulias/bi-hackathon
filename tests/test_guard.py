import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from facelock.config import Config
from facelock.guard import Guard, State, LOCK_INTRUDER, LOCK_AWAY, SHOULDER_START, SHOULDER_END


def run(seq, step=0.7):
    g, t, out = Guard(Config()), 1000.0, []
    for s in seq:
        out += [(round(t - 1000, 1), e) for e in g.update(s, t)]
        t += step
    return out


def test_owner_never_locks():
    assert run([State.OWNER] * 100) == []

def test_head_turn_blip_does_not_lock():
    assert run([State.OWNER] * 10 + [State.NOBODY] * 3 + [State.OWNER] * 10) == []

def test_stranger_locks_after_grace():
    ev = run([State.OWNER] * 5 + [State.STRANGER] * 20)
    assert ev[0][1] == LOCK_INTRUDER   # (a real run is paused while locked)
    assert 2.5 < ev[0][0] - 5 * 0.7 < 5.5   # roughly stranger_grace_s after they sit down

def test_walk_away_locks():
    ev = run([State.OWNER] * 5 + [State.NOBODY] * 30)
    assert ev[0][1] == LOCK_AWAY

def test_shoulder_start_end():
    ev = run([State.OWNER] * 5 + [State.WATCHER] * 8 + [State.OWNER] * 8)
    assert [e for _, e in ev] == [SHOULDER_START, SHOULDER_END]

def test_stranger_flicker_still_locks():
    seq = [State.OWNER] * 3 + [State.STRANGER, State.NOBODY] * 10
    assert LOCK_INTRUDER in [e for _, e in run(seq)]

def test_shoulder_alert_is_fast():
    ev = run([State.OWNER] * 6 + [State.WATCHER] * 6, step=0.5)
    t = [t for t, e in ev if e == SHOULDER_START]
    assert t and t[0] - 6 * 0.5 <= 1.0   # within 1 second of the second face appearing


def test_pause_file(tmp_path, monkeypatch):
    from facelock import pause
    monkeypatch.setattr(pause, "PAUSE_FILE", tmp_path / "p")
    assert pause.remaining() is None
    pause.pause_for(10); assert 590 < pause.remaining() <= 600
    pause.pause_forever(); assert pause.remaining() == float("inf")
    pause.resume(); assert pause.remaining() is None
    (tmp_path / "p").write_text("1")          # expired timestamp -> auto-clears
    assert pause.remaining() is None and not (tmp_path / "p").exists()

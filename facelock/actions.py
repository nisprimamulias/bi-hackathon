"""macOS side effects: lock, speak, notify, detect lock state."""
import ctypes
import plistlib
import subprocess
import sys
from .config import ROOT, FROZEN


def lock_screen() -> None:
    """Lock instantly (independent of the 'require password after N seconds' delay)."""
    try:
        lib = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/login")
        lib.SACLockScreenImmediate()
    except Exception:
        subprocess.run(["pmset", "displaysleepnow"], check=False)


def say(text: str, background: bool = False) -> None:
    cmd = ["say", text]
    if background:
        subprocess.Popen(cmd)
    else:
        subprocess.run(cmd, check=False)


def notify(title: str, message: str) -> None:
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display notification "{esc(message)}" with title "{esc(title)}" sound name "Basso"'
    subprocess.run(["osascript", "-e", script], check=False)


def open_file(path) -> None:
    subprocess.run(["open", str(path)], check=False)


def is_locked() -> bool:
    try:
        out = subprocess.run(["ioreg", "-n", "Root", "-d1", "-a"],
                             capture_output=True, timeout=5).stdout
        data = plistlib.loads(out)
        root = data[0] if isinstance(data, list) else data
        return any(u.get("CGSSessionScreenIsLocked") for u in root.get("IOConsoleUsers", []))
    except Exception:
        return False


class Alert:
    """Centered full-screen warning shown in a separate process (instant, never blocks the camera loop)."""

    def __init__(self):
        self.proc = None

    def show(self, text: str, blur: bool = True) -> None:
        if self.proc and self.proc.poll() is None:
            return
        flags = ["--blur"] if blur else []
        if FROZEN:      # inside the bundled app the executable dispatches on a flag
            cmd = [sys.executable, "--alert", text] + flags
        else:
            cmd = [sys.executable, "-m", "facelock.alert_window", text] + flags
        self.proc = subprocess.Popen(cmd, cwd=str(ROOT) if ROOT.exists() else None,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def hide(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.proc = None

"""Builds "IRIS.app" (a menu bar app launcher). Re-run if you move the project folder.

    .venv/bin/python make_app.py
"""
import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
APP = ROOT / "IRIS.app"
# Apps started from Finder are not allowed to read ~/Documents, so the app runs from its own folder.
RUNTIME = Path.home() / "Library" / "Application Support" / "NotYouLocked"
NAME = "IRIS"


def _bez(p0, c, p1, n=28):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * np.array(p0) + 2 * (1 - t) * t * np.array(c) + t ** 2 * np.array(p1)


def shield_pts():
    """Unit-square outline of a shield (clockwise)."""
    TL, P, TR, RM, B, LM = (.20, .22), (.5, .12), (.80, .22), (.80, .50), (.5, .90), (.20, .50)
    return np.vstack([_bez(TL, (.34, .21), P), _bez(P, (.66, .21), TR), [TR, RM],
                      _bez(RM, (.80, .76), B), _bez(B, (.20, .76), LM), [LM]])


def eye_pts():
    """Almond-shaped eye in the middle of the shield."""
    L, R = (.29, .47), (.71, .47)
    return np.vstack([_bez(L, (.5, .29), R), _bez(R, (.5, .65), L)])


def _poly(img, pts, color, k):
    cv2.fillPoly(img, [np.round(pts * k).astype(np.int32)], color, lineType=cv2.LINE_AA)


def draw_icon(size=1024):
    """IRIS app icon: red shield, white eye, keyhole pupil (eye + lock + shield)."""
    k = size * 2                                   # draw at 2x, shrink for smooth edges
    img = np.zeros((k, k, 4), np.uint8)
    m, r = int(k * 0.06), int(k * 0.2)
    mask = np.zeros((k, k), np.uint8)
    cv2.rectangle(mask, (m + r, m), (k - m - r, k - m), 255, -1)
    cv2.rectangle(mask, (m, m + r), (k - m, k - m - r), 255, -1)
    for cx, cy in [(m + r, m + r), (k - m - r, m + r), (m + r, k - m - r), (k - m - r, k - m - r)]:
        cv2.circle(mask, (cx, cy), r, 255, -1, cv2.LINE_AA)
    img[mask > 0] = (38, 30, 30, 255)                                  # dark tile (BGRA)
    RED, WHITE, DARK = (77, 72, 229, 255), (255, 255, 255, 255), (38, 30, 30, 255)
    _poly(img, shield_pts(), RED, k)                                   # shield
    cv2.polylines(img, [np.round(shield_pts() * 0.0 + shield_pts() * k).astype(np.int32)], True,
                  (140, 136, 245, 255), int(k * 0.012), cv2.LINE_AA)  # light rim
    _poly(img, eye_pts(), WHITE, k)                                    # eye
    cv2.circle(img, (int(.5 * k), int(.47 * k)), int(.095 * k), DARK, -1, cv2.LINE_AA)   # iris
    cv2.circle(img, (int(.5 * k), int(.455 * k)), int(.032 * k), WHITE, -1, cv2.LINE_AA)  # keyhole head
    cv2.fillPoly(img, [np.round(np.array([(.488, .465), (.512, .465), (.522, .52), (.478, .52)]) * k)
                       .astype(np.int32)], WHITE, lineType=cv2.LINE_AA)                  # keyhole stem
    return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)


def build_menubar_icon(dest: Path, px=44):
    """Black-on-transparent 'template' image for the menu bar (macOS tints it automatically)."""
    k = px * 8
    img = np.zeros((k, k, 4), np.uint8)
    pts = shield_pts()
    pts = (pts - 0.5) * 1.12 + 0.5                                     # fill the little canvas
    _poly(img, pts, (0, 0, 0, 255), k)
    eye = (eye_pts() - 0.5) * 1.12 + 0.5
    hole = np.zeros((k, k), np.uint8)
    cv2.fillPoly(hole, [np.round(eye * k).astype(np.int32)], 255, lineType=cv2.LINE_AA)
    img[..., 3] = np.where(hole > 0, 0, img[..., 3])                   # cut the eye out of the shield
    cv2.circle(img, (k // 2, int((.47 - .5) * 1.12 * k + k / 2)), int(.075 * 1.12 * k), (0, 0, 0, 255), -1,
               cv2.LINE_AA)                                            # pupil
    dest.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(dest), cv2.resize(img, (px, px), interpolation=cv2.INTER_AREA))


def build_icns(dest: Path):
    base = draw_icon()
    with tempfile.TemporaryDirectory() as t:
        iset = Path(t) / "icon.iconset"
        iset.mkdir()
        for sz in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = sz * scale
                out = cv2.resize(base, (px, px), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(iset / f"icon_{sz}x{sz}{'@2x' if scale == 2 else ''}.png"), out)
        subprocess.run(["iconutil", "-c", "icns", str(iset), "-o", str(dest)], check=True)


def install_runtime():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    build_menubar_icon(ROOT / "assets" / "menubar.png")
    items = ["facelock", "menubar.py", "run.py", "enroll.py", "pause.py", "requirements.txt", "models", "assets"]
    subprocess.run(["rsync", "-a", "--exclude", "__pycache__", *[str(ROOT / i) for i in items], str(RUNTIME) + "/"], check=True)
    if not (RUNTIME / "data").exists() and (ROOT / "data").exists():   # first install: bring your enrolment along
        shutil.copytree(ROOT / "data", RUNTIME / "data")
    (RUNTIME / "data").mkdir(exist_ok=True)
    if not (RUNTIME / ".venv" / "bin" / "python").exists():
        print("Creating Python environment (one time, ~1 min)...")
        subprocess.run(["python3", "-m", "venv", str(RUNTIME / ".venv")], check=True)
        subprocess.run([str(RUNTIME / ".venv" / "bin" / "pip"), "install", "-q", "-U", "pip"], check=True)
        subprocess.run([str(RUNTIME / ".venv" / "bin" / "pip"), "install", "-q", "-r", str(RUNTIME / "requirements.txt")], check=True)


def main():
    install_runtime()
    if APP.exists():
        shutil.rmtree(APP)
    macos, res = APP / "Contents" / "MacOS", APP / "Contents" / "Resources"
    macos.mkdir(parents=True)
    res.mkdir(parents=True)
    # Tiny compiled launcher: macOS attributes camera permission to the app that spawns Python.
    src = Path(tempfile.mkdtemp()) / "launcher.c"
    src.write_text(f'''#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/wait.h>
extern char **environ;
int main(void) {{
    chdir("{RUNTIME}");
    freopen("{RUNTIME}/data/app.log", "a", stdout);
    freopen("{RUNTIME}/data/app.log", "a", stderr);
    char *argv[] = {{"arch", "-arm64", "{RUNTIME}/.venv/bin/python", "{RUNTIME}/menubar.py", NULL}};
    pid_t pid;
    if (posix_spawn(&pid, "/usr/bin/arch", NULL, NULL, argv, environ) != 0) return 1;
    int st;
    waitpid(pid, &st, 0);
    return 0;
}}
''')
    subprocess.run(["clang", "-arch", "arm64", "-O1", "-o", str(macos / "launcher"), str(src)], check=True)
    build_icns(res / "icon.icns")
    plistlib.dump({
        "CFBundleName": NAME, "CFBundleDisplayName": NAME,
        "CFBundleIdentifier": "local.notyoulocked", "CFBundleVersion": "1.0",
        "CFBundleExecutable": "launcher", "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "icon", "LSUIElement": True,     # menu bar only, no Dock icon
        "NSCameraUsageDescription": "IRIS checks who is in front of your Mac. Images never leave this laptop.",
    }, open(APP / "Contents" / "Info.plist", "wb"))
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(APP)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Built {APP}\nRuntime: {RUNTIME}")


if __name__ == "__main__":
    main()

"""Builds "Not You Locked.app" (a menu bar app launcher). Re-run if you move the project folder.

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
APP = ROOT / "Not You Locked.app"
# Apps started from Finder are not allowed to read ~/Documents, so the app runs from its own folder.
RUNTIME = Path.home() / "Library" / "Application Support" / "NotYouLocked"
NAME = "Not You Locked"


def draw_icon(size=1024):
    img = np.zeros((size, size, 4), np.uint8)
    # rounded dark square
    m, r = int(size * 0.06), int(size * 0.2)
    mask = np.zeros((size, size), np.uint8)
    cv2.rectangle(mask, (m + r, m), (size - m - r, size - m), 255, -1)
    cv2.rectangle(mask, (m, m + r), (size - m, size - m - r), 255, -1)
    for cx, cy in [(m + r, m + r), (size - m - r, m + r), (m + r, size - m - r), (size - m - r, size - m - r)]:
        cv2.circle(mask, (cx, cy), r, 255, -1)
    img[mask > 0] = (40, 30, 30, 255)          # BGRA
    # padlock
    s = size
    cv2.ellipse(img, (s // 2, int(s * .42)), (int(s * .17), int(s * .2)), 0, 180, 360, (255, 255, 255, 255), int(s * .06))
    cv2.line(img, (s // 2 - int(s * .17), int(s * .42)), (s // 2 - int(s * .17), int(s * .5)), (255, 255, 255, 255), int(s * .06))
    cv2.line(img, (s // 2 + int(s * .17), int(s * .42)), (s // 2 + int(s * .17), int(s * .5)), (255, 255, 255, 255), int(s * .06))
    cv2.rectangle(img, (int(s * .27), int(s * .5)), (int(s * .73), int(s * .78)), (60, 60, 230, 255), -1)
    cv2.circle(img, (s // 2, int(s * .62)), int(s * .045), (255, 255, 255, 255), -1)
    cv2.rectangle(img, (s // 2 - int(s * .018), int(s * .62)), (s // 2 + int(s * .018), int(s * .7)), (255, 255, 255, 255), -1)
    return img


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
    items = ["facelock", "menubar.py", "run.py", "enroll.py", "pause.py", "requirements.txt", "models"]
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
        "NSCameraUsageDescription": "Not You? Locked. checks who is in front of your Mac. Images never leave this laptop.",
    }, open(APP / "Contents" / "Info.plist", "wb"))
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(APP)], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"Built {APP}\nRuntime: {RUNTIME}")


if __name__ == "__main__":
    main()

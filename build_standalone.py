"""Builds a self-contained 'IRIS.app' + .dmg (Apple Silicon). No Python needed on the target Mac.

    .venv/bin/pip install pyinstaller
    .venv/bin/python build_standalone.py
Output: dist/IRIS.app and dist/IRIS.dmg
"""
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from facelock.models import ensure_models
from make_app import build_icns, build_menubar_icon

ROOT = Path(__file__).resolve().parent
NAME = "IRIS"
DIST = ROOT / "dist"
BUILD = ROOT / "build"

README = """IRIS: NOT YOU? LOCKED.  -  how to open it
====================================

1. Drag "IRIS" into the Applications folder.
2. Open it from Applications. A lock icon appears at the top of your screen.
3. First time only: a window helps you register your face. Allow the camera when macOS asks.

If macOS says it "cannot verify" the app (this app is not from the App Store):
   a) Click "Done" (not "Move to Trash").
   b) Open System Settings > Privacy & Security.
   c) Scroll down to the message about "IRIS" and click "Open Anyway".
      (Terminal alternative: xattr -dr com.apple.quarantine /Applications/IRIS.app)
   d) Enter your password or use Touch ID, then click "Open".
You only need to do this once.

Your face photos never leave your Mac.
Pause it before sharing your screen: click the lock icon > Pause protection.
"""


def main():
    ensure_models()
    for d in (DIST, BUILD):
        shutil.rmtree(d, ignore_errors=True)
    DIST.mkdir()
    BUILD.mkdir()
    icns = BUILD / "icon.icns"
    build_icns(icns)
    build_menubar_icon(ROOT / "assets" / "menubar.png")

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", NAME, "--icon", str(icns), "--osx-bundle-identifier", "local.notyoulocked",
           "--add-data", f"{ROOT / 'models'}:models", "--add-data", f"{ROOT / 'assets'}:assets",
           "--hidden-import", "AppKit", "--hidden-import", "Foundation", "--hidden-import", "AVFoundation",
           "--hidden-import", "objc", "--hidden-import", "PyObjCTools.AppHelper",
           "--hidden-import", "rumps", "--hidden-import", "menubar",
           "--distpath", str(DIST), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD),
           "--paths", str(ROOT), str(ROOT / "app_main.py")]
    subprocess.run(cmd, check=True, cwd=ROOT)

    app = DIST / f"{NAME}.app"
    plist_path = app / "Contents" / "Info.plist"
    info = plistlib.loads(plist_path.read_bytes())
    info.update({
        "LSUIElement": True,                       # menu bar only, no Dock icon
        "CFBundleDisplayName": NAME,
        "CFBundleShortVersionString": "1.0",
        "LSMinimumSystemVersion": "12.0",
        "NSCameraUsageDescription": "IRIS checks who is in front of your Mac. "
                                    "Images are processed on this laptop and never uploaded.",
    })
    plist_path.write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(app)], check=True)

    stage = Path(tempfile.mkdtemp())
    shutil.copytree(app, stage / app.name, symlinks=True)
    (stage / "Applications").symlink_to("/Applications")
    (stage / "READ ME FIRST.txt").write_text(README)
    dmg = DIST / "IRIS.dmg"
    subprocess.run(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(stage), "-ov", "-format", "UDZO",
                    str(dmg)], check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(stage)
    print(f"\nBuilt: {app}\nBuilt: {dmg}  ({dmg.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()

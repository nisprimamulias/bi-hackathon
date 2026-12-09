"""Friendly face enrolment window (name + live preview + guided poses).

Run as its own process: exit code 0 = enrolment saved, 1 = cancelled.
    python -m facelock.enroll_gui          (the standalone app runs it as:  app --enroll)
"""
import os
import subprocess
import sys
import time

os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")   # we ask for camera access ourselves

import cv2
import numpy as np
from AppKit import (NSApplication, NSWindow, NSImageView, NSImage, NSTextField, NSButton, NSProgressIndicator,
                    NSFont, NSColor, NSMakeRect, NSTextAlignmentCenter, NSSound)
from AVFoundation import AVCaptureDevice, AVMediaTypeVideo
from Foundation import NSObject, NSData, NSTimer, NSFullUserName
from PyObjCTools import AppHelper

from facelock.config import Config, DATA, OWNER_FILE
from facelock.engine import FaceEngine

N = 10
PROMPTS = ["Look straight at the camera", "Turn your head slightly left", "Turn your head slightly right",
           "Lift your chin a little", "Lower your chin a little", "Smile", "Relax: neutral face",
           "Glasses on or off? Switch if you use them", "Lean back a little", "Lean in a little closer"]
SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera"
W, H = 560, 700


def label(text, rect, size, bold=False, color=None, center=True):
    t = NSTextField.alloc().initWithFrame_(rect)
    t.setStringValue_(text)
    t.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    t.setTextColor_(color or NSColor.labelColor())
    if center:
        t.setAlignment_(NSTextAlignmentCenter)
    t.setBezeled_(False); t.setDrawsBackground_(False); t.setEditable_(False)
    return t


class Controller(NSObject):
    def setup(self):
        self.cfg = Config.load()
        self.engine = FaceEngine(self.cfg)
        self.cap = None
        self.feats = []
        self.capturing = False
        self.last = 0.0
        self.finished = False
        self.requested = False

        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, H), 7, 2, False)          # titled | closable | miniaturizable
        self.win.setTitle_("Set up IRIS")
        self.win.center()
        self.win.setDelegate_(self)
        v = self.win.contentView()
        v.addSubview_(label("Let's teach your Mac who you are", NSMakeRect(20, H - 70, W - 40, 34), 24, bold=True))
        v.addSubview_(label("Photos stay on this laptop and are never uploaded.",
                            NSMakeRect(20, H - 98, W - 40, 22), 13, color=NSColor.secondaryLabelColor()))

        v.addSubview_(label("Your name (the Mac will say it):", NSMakeRect(20, H - 142, 230, 22), 13, center=False))
        self.name = NSTextField.alloc().initWithFrame_(NSMakeRect(250, H - 146, W - 270, 26))
        default = self.cfg.owner_name if self.cfg.owner_name != "Owner" else (NSFullUserName() or "").split(" ")[0]
        self.name.setStringValue_(default)
        v.addSubview_(self.name)

        self.preview = NSImageView.alloc().initWithFrame_(NSMakeRect(40, H - 142 - 20 - 360, W - 80, 360))
        self.preview.setImageScaling_(3)                  # proportionally up or down
        v.addSubview_(self.preview)

        self.msg = label("Starting the camera...", NSMakeRect(20, 150, W - 40, 56), 18, bold=True)
        v.addSubview_(self.msg)

        self.bar = NSProgressIndicator.alloc().initWithFrame_(NSMakeRect(60, 118, W - 120, 14))
        self.bar.setIndeterminate_(False)
        self.bar.setMinValue_(0); self.bar.setMaxValue_(N); self.bar.setDoubleValue_(0)
        v.addSubview_(self.bar)
        self.count = label("0 / %d" % N, NSMakeRect(20, 92, W - 40, 20), 12, color=NSColor.secondaryLabelColor())
        v.addSubview_(self.count)

        self.start = NSButton.alloc().initWithFrame_(NSMakeRect(W - 180, 30, 150, 40))
        self.start.setTitle_("Start")
        self.start.setBezelStyle_(1)
        self.start.setKeyEquivalent_("\r")
        self.start.setTarget_(self); self.start.setAction_(b"startClicked:")
        v.addSubview_(self.start)
        cancel = NSButton.alloc().initWithFrame_(NSMakeRect(30, 30, 110, 40))
        cancel.setTitle_("Cancel"); cancel.setBezelStyle_(1)
        cancel.setTarget_(self); cancel.setAction_(b"cancelClicked:")
        v.addSubview_(cancel)
        self.settings = NSButton.alloc().initWithFrame_(NSMakeRect(150, 30, 230, 40))
        self.settings.setTitle_("Open Camera Settings")
        self.settings.setBezelStyle_(1)
        self.settings.setTarget_(self); self.settings.setAction_(b"settingsClicked:")
        self.settings.setHidden_(True)
        v.addSubview_(self.settings)

        self.start.setEnabled_(False)
        self.win.makeKeyAndOrderFront_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.06, self, b"tick:", None, True)

    def windowWillClose_(self, note):             # red close button
        os._exit(0 if self.finished else 1)

    # -- buttons ---------------------------------------------------------
    def startClicked_(self, sender):
        if not str(self.name.stringValue()).strip():
            self.msg.setStringValue_("Please type your name first")
            return
        self.name.setEnabled_(False)
        self.start.setEnabled_(False)
        self.start.setTitle_("Scanning...")
        self.capturing = True

    def cancelClicked_(self, sender):
        os._exit(1)

    def settingsClicked_(self, sender):
        subprocess.run(["open", SETTINGS_URL], check=False)

    # -- camera loop -----------------------------------------------------
    def tick_(self, timer):
        if self.finished:
            return
        status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeVideo)
        if status == 0:
            if not self.requested:
                self.requested = True
                AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeVideo, lambda ok: None)
            self.msg.setStringValue_("macOS is asking for camera access.\nClick Allow in the popup.")
            return
        if status != 3:
            self.msg.setStringValue_("Camera access is off.\nTurn it on for this app, then come back.")
            self.settings.setHidden_(False)
            return
        self.settings.setHidden_(True)
        if self.cap is None:
            self.cap = cv2.VideoCapture(self.cfg.camera_index)
            if not self.cap.isOpened():
                self.cap = None
                self.msg.setStringValue_("I can't open the camera. Is another app using it?")
                return
        ok, frame = self.cap.read()
        if not ok:
            return
        small, faces = self.engine.detect(frame)
        good = len(faces) == 1 and min(faces[0][2:4]) >= 80
        now = time.time()

        if self.capturing:
            if good and now - self.last > 1.2:
                self.feats.append(self.engine.embed(small, faces[0]))
                self.last = now
                NSSound.soundNamed_("Tink").play()
                self.bar.setDoubleValue_(len(self.feats))
                self.count.setStringValue_("%d / %d" % (len(self.feats), N))
                if len(self.feats) >= N:
                    return self.finish()
            prompt = PROMPTS[len(self.feats) % len(PROMPTS)]
            self.msg.setStringValue_(prompt if good else "I need one clear face.\nMove a little closer, with good light.")
        else:
            self.msg.setStringValue_("Type your name, then press Start." if good or not faces
                                     else "Only one person should be in view.")
            self.start.setEnabled_(good)

        vis = small.copy()
        for f in faces:
            x, y, w, h = (int(v) for v in f[:4])
            cv2.rectangle(vis, (x, y), (x + w, y + h), (80, 200, 80) if good else (60, 60, 230), 3)
        vis = cv2.flip(vis, 1)                       # mirror, like a real mirror
        ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            img = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(buf.tobytes(), len(buf)))
            self.preview.setImage_(img)

    def finish(self):
        self.finished = True
        if self.cap:
            self.cap.release()
        DATA.mkdir(parents=True, exist_ok=True)
        np.save(OWNER_FILE, np.stack(self.feats))
        self.cfg.owner_name = str(self.name.stringValue()).strip() or "Owner"
        self.cfg.save()
        self.msg.setStringValue_("All set, %s!\nProtection starts now." % self.cfg.owner_name)
        self.start.setHidden_(True)
        NSSound.soundNamed_("Glass").play()
        AppHelper.callLater(1.6, lambda: os._exit(0))


def main():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(0)       # regular app so the window can take focus
    ctl = Controller.alloc().init()
    ctl.setup()
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()

"""Big centered warning window with pause buttons. Run as a subprocess; the parent can kill it.

    python -m facelock.alert_window "TEXT" [--blur]

Buttons: Pause 5 min / 15 min / 1 hour (writes the shared pause file, then exits) and Dismiss.
"""
import os
import sys

from AppKit import (NSApplication, NSWindow, NSScreen, NSVisualEffectView, NSTextField, NSBox, NSButton,
                    NSColor, NSFont, NSScreenSaverWindowLevel, NSMakeRect, NSBackingStoreBuffered,
                    NSTextAlignmentCenter, NSMutableParagraphStyle, NSFontAttributeName,
                    NSForegroundColorAttributeName, NSParagraphStyleAttributeName,
                    NSUnderlineStyleAttributeName)
from Foundation import NSObject, NSAttributedString
from PyObjCTools import AppHelper

from facelock import pause

BUTTONS = [("Pause 5 min", 5, "outline"), ("Pause 15 min", 15, "primary"),
           ("Pause 1 hour", 60, "outline"), ("Dismiss", 0, "text")]


class KeyWindow(NSWindow):
    """Borderless windows refuse clicks by default; this one can take them."""
    def canBecomeKeyWindow(self):
        return True


class Handler(NSObject):
    def clicked_(self, sender):
        minutes = int(sender.tag())
        if minutes > 0:
            pause.pause_for(minutes)
        os._exit(0)


def label(text, rect, size, bold=True):
    t = NSTextField.alloc().initWithFrame_(rect)
    t.setStringValue_(text)
    t.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    t.setTextColor_(NSColor.whiteColor())
    t.setAlignment_(NSTextAlignmentCenter)
    t.setBezeled_(False); t.setDrawsBackground_(False); t.setEditable_(False)
    return t


def make_banner(rect):
    b = NSBox.alloc().initWithFrame_(rect)
    b.setBoxType_(4)            # custom
    b.setBorderType_(0)
    b.setTitlePosition_(0)
    b.setFillColor_(NSColor.colorWithCalibratedRed_green_blue_alpha_(0.85, 0.08, 0.1, 0.97))
    b.setCornerRadius_(28)
    b.setContentViewMargins_((0, 0))
    return b


RED = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.85, 0.08, 0.1, 1.0)


def make_pill(rect, filled):
    """Rounded button background: solid white (primary) or white outline (secondary)."""
    b = NSBox.alloc().initWithFrame_(rect)
    b.setBoxType_(4)
    b.setTitlePosition_(0)
    b.setCornerRadius_(rect.size.height / 2)
    b.setContentViewMargins_((0, 0))
    if filled:
        b.setBorderType_(0)
        b.setFillColor_(NSColor.whiteColor())
    else:
        b.setBorderType_(1)
        b.setBorderColor_(NSColor.whiteColor())
        b.setBorderWidth_(2.5)
        b.setFillColor_(NSColor.clearColor())
    return b


def styled(title, style):
    para = NSMutableParagraphStyle.alloc().init()
    para.setAlignment_(NSTextAlignmentCenter)
    attrs = {
        NSFontAttributeName: NSFont.boldSystemFontOfSize_(19 if style != "text" else 15)
        if style != "text" else NSFont.systemFontOfSize_(15),
        NSForegroundColorAttributeName: RED if style == "primary" else NSColor.whiteColor(),
        NSParagraphStyleAttributeName: para,
    }
    if style == "text":
        attrs[NSUnderlineStyleAttributeName] = 1
    return NSAttributedString.alloc().initWithString_attributes_(title, attrs)


def make_window(frame):
    w = KeyWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, NSBackingStoreBuffered, False)
    w.setLevel_(NSScreenSaverWindowLevel + 1)
    w.setOpaque_(False)
    w.setBackgroundColor_(NSColor.clearColor())
    w.setCollectionBehavior_(1 << 0 | 1 << 4)  # all spaces + stationary
    return w


def main():
    text = sys.argv[1] if len(sys.argv) > 1 else "SOMEONE IS LOOKING AT YOUR SCREEN"
    blur = "--blur" in sys.argv
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)  # accessory: no Dock icon
    handler = Handler.alloc().init()
    keep, buttons = [handler], []
    for screen in NSScreen.screens():
        f = screen.frame()
        if blur:
            win = make_window(f)
            bg = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, f.size.width, f.size.height))
            bg.setMaterial_(3); bg.setBlendingMode_(0); bg.setState_(1)
            win.setContentView_(bg)
        bw, bh = min(1100, f.size.width - 80), 350
        if blur:
            banner = make_banner(NSMakeRect((f.size.width - bw) / 2, (f.size.height - bh) / 2, bw, bh))
            bg.addSubview_(banner)
        else:
            win = make_window(NSMakeRect(f.origin.x + (f.size.width - bw) / 2,
                                         f.origin.y + (f.size.height - bh) / 2, bw, bh))
            banner = make_banner(NSMakeRect(0, 0, bw, bh))
            win.setContentView_(banner)
        inner = banner.contentView()
        inner.addSubview_(label("⚠️", NSMakeRect(0, bh - 95, bw, 75), 56))
        inner.addSubview_(label(text, NSMakeRect(20, bh - 165, bw - 40, 55), 38))
        inner.addSubview_(label("Presenting or sharing your screen? Pause protection:",
                                NSMakeRect(20, 128, bw - 40, 30), 20, bold=False))
        # Hierarchy: one filled primary, outlined secondaries, quiet text-only Dismiss.
        widths = {"outline": 200, "primary": 240}
        row = [b for b in BUTTONS if b[2] != "text"]
        gap = 18
        x = (bw - (sum(widths[s] for _, _, s in row) + gap * (len(row) - 1))) / 2
        for title, minutes, style in BUTTONS:
            if style == "text":
                rect = NSMakeRect((bw - 160) / 2, 14, 160, 30)
            else:
                rect = NSMakeRect(x, 58, widths[style], 54)
                x += widths[style] + gap
                shape = make_pill(rect, filled=(style == "primary"))
                inner.addSubview_(shape)
            btn = NSButton.alloc().initWithFrame_(rect)     # transparent, sits on top of the pill
            btn.setBordered_(False)
            btn.setAttributedTitle_(styled(title, style))
            btn.setTag_(minutes)
            btn.setTarget_(handler)
            btn.setAction_(b"clicked:")
            inner.addSubview_(btn)
            buttons.append(btn)
        win.orderFrontRegardless()
        win.makeKeyWindow()
        keep.append(win)
    app.activateIgnoringOtherApps_(True)
    selftest = os.environ.get("ALERT_SELFTEST")        # used by tests: click button N after 1s
    if selftest is not None:
        AppHelper.callLater(1.0, lambda: buttons[int(selftest)].performClick_(None))
    AppHelper.callLater(120, lambda: os._exit(0))      # safety: never linger
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()

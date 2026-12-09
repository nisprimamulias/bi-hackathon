"""Big centered warning window. Run as a subprocess; the parent kills it to dismiss.

    python -m facelock.alert_window "TEXT" [--blur]
"""
import os
import sys
from AppKit import (NSApplication, NSWindow, NSScreen, NSVisualEffectView, NSTextField, NSView,
                    NSColor, NSFont, NSBox, NSScreenSaverWindowLevel, NSMakeRect, NSBackingStoreBuffered,
                    NSTextAlignmentCenter)
from PyObjCTools import AppHelper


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


def make_window(frame):
    w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, NSBackingStoreBuffered, False)
    w.setLevel_(NSScreenSaverWindowLevel + 1)
    w.setOpaque_(False)
    w.setBackgroundColor_(NSColor.clearColor())
    w.setIgnoresMouseEvents_(True)
    w.setCollectionBehavior_(1 << 0 | 1 << 4)  # all spaces + stationary
    return w


def main():
    text = sys.argv[1] if len(sys.argv) > 1 else "SOMEONE IS LOOKING AT YOUR SCREEN"
    blur = "--blur" in sys.argv
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)  # accessory: no Dock icon
    keep = []
    for i, screen in enumerate(NSScreen.screens()):
        f = screen.frame()
        if blur:
            win = make_window(f)
            bg = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, f.size.width, f.size.height))
            bg.setMaterial_(3); bg.setBlendingMode_(0); bg.setState_(1)
            win.setContentView_(bg)
            holder = bg
        # banner centered on every screen
        bw, bh = min(1100, f.size.width - 80), 260
        bx, by = f.origin.x + (f.size.width - bw) / 2, f.origin.y + (f.size.height - bh) / 2
        if blur:
            banner = make_banner(NSMakeRect((f.size.width - bw) / 2, (f.size.height - bh) / 2, bw, bh))
            holder.addSubview_(banner)
            blur_win = win
        else:
            blur_win = make_window(NSMakeRect(bx, by, bw, bh))
            banner = make_banner(NSMakeRect(0, 0, bw, bh))
            blur_win.setContentView_(banner)
        inner = banner.contentView()
        inner.addSubview_(label("⚠️", NSMakeRect(0, bh - 100, bw, 80), 60))
        inner.addSubview_(label(text, NSMakeRect(20, bh / 2 - 40, bw - 40, 60), 40))
        inner.addSubview_(label("Someone else can see your screen", NSMakeRect(20, 30, bw - 40, 40), 22, bold=False))
        blur_win.orderFrontRegardless()
        keep.append(blur_win)
    AppHelper.callLater(60, lambda: os._exit(0))  # safety: never linger
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()

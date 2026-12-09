"""Renders an animated explainer video with voice-over (macOS `say`) -> dist/NotYouLocked-explainer.mp4

    python3 -m venv /tmp/vid && /tmp/vid/bin/pip install pillow numpy imageio-ffmpeg
    /tmp/vid/bin/python tools/make_explainer.py            # full render
    /tmp/vid/bin/python tools/make_explainer.py --preview  # PNG stills only, to check the look
"""
import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "IRIS-explainer.mp4"
W, H, FPS, S = 1280, 720, 30, 2           # S = supersampling factor for smooth edges
VOICE, RATE = "Samantha", 150
VOICE_FX = "[[volm 0.80]][[pbas 50]]"      # softer: quieter + slightly higher pitch

BG, PANEL, LINE = (14, 15, 19), (23, 25, 34), (46, 49, 62)
TEXT, MUTED = (243, 244, 248), (162, 167, 184)
RED, GREEN, WHITE, SKIN = (229, 72, 77), (61, 214, 140), (255, 255, 255), (118, 126, 150)

# (voice-over, scene name). Scene length = voice length + padding.
SCRIPT = [
    ("Meet IRIS. The Identity Recognition and Intrusion Shield for your Mac.", "title"),
    ("Why does this matter? We work with confidential data every day, and one glance from the wrong person "
     "is a leak. In our own teams, a forgotten lock means a colleague hacks your laptop as a prank. "
     "Today it's a joke. Tomorrow it could be a breach. Locking is manual, and people forget.", "why"),
    ("It's a Mac menu bar app. The webcam checks who is actually at the keyboard. "
     "Everything runs on your laptop, with no cloud and no account.", "how"),
    ("If it isn't you, or nobody is there, the Mac speaks up, takes a photo, and locks, in about three seconds.",
     "intruder"),
    ("When you come back, a report shows who tried, and exactly when.", "report"),
    ("A second face over your shoulder blurs your screen and warns you within a second. "
     "And if you want to share your screen? Easy. You can pause in just one click.", "shoulder"),
    ("Your face data never leaves your Mac. Anyone can install it from a simple download, "
     "and register their face in under a minute.", "privacy"),
    ("IRIS. Not you? Locked. Your laptop, only yours.", "outro"),
    (None, "credits"),        # silent credits card
]
TEAM = ["Nisprima Suparman", "Albers Dwiyanda", "Laela Biella"]

# ---------------------------------------------------------------- helpers
_fonts = {}


def font(px, bold=False):
    key = (px, bold)
    if key not in _fonts:
        try:
            f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", px)
            f.set_variation_by_name("Bold" if bold else "Regular")
        except Exception:
            f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", px, index=1 if bold else 0)
        _fonts[key] = f
    return _fonts[key]


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def seg(t, a, b):
    """0..1 progress of t inside [a, b] (eased)."""
    return ease((t - a) / (b - a)) if b > a else float(t >= a)


def mix(c1, c2, a):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * clamp(a)) for i in range(3))


class Canvas:
    def __init__(self):
        self.im = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.im)

    def rect(self, x, y, w, h, fill=None, outline=None, r=0, width=2):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], radius=r * S, fill=fill,
                                 outline=outline, width=int(width * S))

    def circle(self, cx, cy, r, fill=None, outline=None, width=2):
        self.d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=fill, outline=outline,
                       width=int(width * S))

    def line(self, pts, fill, width=3):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(width * S), joint="curve")

    def poly(self, pts, fill):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill)

    def text(self, x, y, s, size, fill=TEXT, bold=False, anchor="mm"):
        self.d.text((x * S, y * S), s, font=font(int(size * S), bold), fill=fill, anchor=anchor)

    def width(self, s, size, bold=False):
        return self.d.textlength(s, font=font(int(size * S), bold)) / S

    def blur_region(self, x, y, w, h, radius):
        box = (int(x * S), int(y * S), int((x + w) * S), int((y + h) * S))
        crop = self.im.crop(box).filter(ImageFilter.GaussianBlur(radius * S))
        self.im.paste(crop, box)
        self.d = ImageDraw.Draw(self.im)

    def frame(self):
        return self.im.resize((W, H), Image.LANCZOS)


def lock_icon(c, cx, cy, size, bg=RED, fg=WHITE):
    c.rect(cx - size / 2, cy - size / 2, size, size, fill=bg, r=size * 0.26)
    bw, bh = size * 0.5, size * 0.36
    c.rect(cx - bw / 2, cy - bh / 2 + size * 0.1, bw, bh, fill=fg, r=size * 0.06)
    sw = bw * 0.62
    c.d.arc([(cx - sw / 2) * S, (cy - size * 0.32) * S, (cx + sw / 2) * S, (cy + size * 0.1) * S], 180, 360,
            fill=fg, width=int(size * 0.07 * S))
    c.line([(cx - sw / 2, cy - size * 0.11), (cx - sw / 2, cy - bh / 2 + size * 0.1)], fg, size * 0.07)
    c.line([(cx + sw / 2, cy - size * 0.11), (cx + sw / 2, cy - bh / 2 + size * 0.1)], fg, size * 0.07)


def avatar(c, cx, cy, k, col=SKIN):
    c.d.pieslice([(cx - 62 * k) * S, (cy + 4 * k) * S, (cx + 62 * k) * S, (cy + 120 * k) * S], 180, 360, fill=col)
    c.circle(cx, cy - 34 * k, 40 * k, fill=col)


def face_box(c, cx, cy, k, col, label, a=1.0, scan=None):
    x0, y0, x1, y1 = cx - 56 * k, cy - 92 * k, cx + 56 * k, cy + 22 * k
    col = mix(PANEL, col, a)
    L = 22 * k
    for (px, py, dx, dy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        c.line([(px + dx * L, py), (px, py), (px, py + dy * L)], col, 4)
    if scan is not None:
        yy = y0 + (y1 - y0) * scan
        c.line([(x0 + 6, yy), (x1 - 6, yy)], mix(PANEL, col, 0.55), 2)
    tw = c.width(label, 15 * k + 2, True) + 22
    c.rect(cx - tw / 2, y0 - 34 * k, tw, 26 * k, fill=col, r=13 * k)
    c.text(cx, y0 - 21 * k, label, 15 * k + 2, fill=(10, 12, 16), bold=True)


def laptop(c, cx, cy, w=560, h=340, screen=(20, 22, 30), cam=GREEN):
    c.rect(cx - w / 2, cy - h / 2, w, h, fill=PANEL, outline=LINE, r=18, width=3)
    c.rect(cx - w / 2 + 16, cy - h / 2 + 16, w - 32, h - 32, fill=screen, r=8)
    c.circle(cx, cy - h / 2 + 8, 3.5, fill=cam)
    c.poly([(cx - w / 2 - 36, cy + h / 2 + 2), (cx + w / 2 + 36, cy + h / 2 + 2),
            (cx + w / 2 + 14, cy + h / 2 + 22), (cx - w / 2 - 14, cy + h / 2 + 22)], fill=LINE)
    return (cx - w / 2 + 16, cy - h / 2 + 16, w - 32, h - 32)


def fake_content(c, x, y, w, h, a=1.0):
    col = mix((20, 22, 30), (88, 96, 120), a)
    c.rect(x + 22, y + 22, w * 0.55, 16, fill=col, r=8)
    for i in range(6):
        c.rect(x + 22, y + 60 + i * 30, w * (0.9 - 0.08 * (i % 3)), 12, fill=mix((20, 22, 30), (58, 64, 84), a), r=6)
    c.rect(x + w - 150, y + h - 80, 120, 52, fill=mix((20, 22, 30), (70, 110, 180), a), r=10)


def chip(c, cx, cy, s, a=1.0, col=GREEN, size=19):
    if a <= 0.01:
        return
    tw = c.width(s, size, True) + 36
    c.rect(cx - tw / 2, cy - 19, tw, 38, fill=mix(BG, PANEL, a), outline=mix(BG, col, a), r=19, width=2)
    c.text(cx, cy, s, size, fill=mix(BG, TEXT, a), bold=True)


def fade_text(c, x, y, s, size, a, fill=TEXT, bold=False):
    if a > 0.01:
        c.text(x, y, s, size, fill=mix(BG, fill, a), bold=bold)


def checkmark(c, cx, cy, r, p):
    c.circle(cx, cy, r, fill=mix(BG, GREEN, p))
    if p > 0.5:
        c.line([(cx - r * .45, cy + r * .02), (cx - r * .1, cy + r * .38), (cx + r * .5, cy - r * .35)], (10, 12, 16), 3.5)


def cursor(c, x, y):
    c.poly([(x, y), (x, y + 30), (x + 8, y + 23), (x + 14, y + 36), (x + 20, y + 33), (x + 14, y + 21), (x + 25, y + 21)],
           WHITE)
    c.d.line([(x * S, y * S)], fill=(0, 0, 0))


def popup(c, cx, cy, scale, a, hover=None, pressed=None):
    """The red warning card, as in the real app."""
    w, h = 640 * scale, 215 * scale
    x, y = cx - w / 2, cy - h / 2
    c.rect(x, y, w, h, fill=mix(BG, RED, a), r=22 * scale)
    k = scale
    c.poly([(cx, y + 18 * k), (cx - 17 * k, y + 50 * k), (cx + 17 * k, y + 50 * k)], mix(BG, (255, 200, 40), a))
    c.text(cx, y + 42 * k, "!", 15 * k, fill=(60, 30, 0), bold=True)
    c.text(cx, y + 78 * k, "SOMEONE IS LOOKING AT YOUR SCREEN", 25 * k, fill=mix(BG, WHITE, a), bold=True)
    c.text(cx, y + 108 * k, "Presenting or sharing your screen? Pause protection:", 13.5 * k, fill=mix(BG, (255, 225, 225), a))
    labels = [("Pause 5 min", 0), ("Pause 15 min", 1), ("Pause 1 hour", 0)]
    bwid, gap = 150 * k, 12 * k
    tot = 3 * bwid + 2 * gap
    bx = cx - tot / 2
    pos = {}
    for i, (lab, prim) in enumerate(labels):
        px = bx + i * (bwid + gap)
        pos[i] = (px + bwid / 2, y + 147 * k)
        hi = hover == i
        if prim or pressed == i:
            c.rect(px, y + 128 * k, bwid, 38 * k, fill=mix(BG, WHITE, a), r=19 * k)
            c.text(px + bwid / 2, y + 147 * k, lab, 14.5 * k, fill=mix(BG, RED, a), bold=True)
        else:
            c.rect(px, y + 128 * k, bwid, 38 * k, outline=mix(BG, WHITE, a), r=19 * k, width=2)
            c.text(px + bwid / 2, y + 147 * k, lab, 14.5 * k, fill=mix(BG, WHITE, a), bold=True)
    c.text(cx, y + 188 * k, "Dismiss", 12.5 * k, fill=mix(BG, (255, 215, 215), a))
    return pos


# ---------------------------------------------------------------- scenes (t in 0..1 of scene length)
def _bez(p0, c, p1, n=24):
    out = []
    for i in range(n + 1):
        t = i / n
        out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t ** 2 * p1[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t ** 2 * p1[1]))
    return out


def iris_logo(c, cx, cy, size, a=1.0):
    """IRIS mark: red shield, white eye, keyhole pupil."""
    def P(pts):
        return [(cx + (x - .5) * size, cy + (y - .5) * size) for x, y in pts]
    TL, Pk, TR, RM, B, LM = (.20, .22), (.5, .12), (.80, .22), (.80, .50), (.5, .90), (.20, .50)
    sh = (_bez(TL, (.34, .21), Pk) + _bez(Pk, (.66, .21), TR) + [TR, RM] + _bez(RM, (.80, .76), B)
          + _bez(B, (.20, .76), LM) + [LM])
    c.poly(P(sh), mix(BG, RED, a))
    L, R = (.29, .47), (.71, .47)
    c.poly(P(_bez(L, (.5, .29), R) + _bez(R, (.5, .65), L)), mix(BG, WHITE, a))
    ex, ey = cx, cy + (.47 - .5) * size
    c.circle(ex, ey, .095 * size, fill=mix(BG, (38, 30, 30), a))
    c.circle(ex, ey - .015 * size, .032 * size, fill=mix(BG, WHITE, a))
    c.poly([(ex - .012 * size, ey - .005 * size), (ex + .012 * size, ey - .005 * size),
            (ex + .022 * size, ey + .05 * size), (ex - .022 * size, ey + .05 * size)], mix(BG, WHITE, a))


def acronym_line(c, cx, cy, size, a=1.0):
    """'Identity Recognition & Intrusion Shield' with the I, R, I, S picked out in red."""
    words = [("I", "dentity"), ("R", "ecognition"), ("&", ""), ("I", "ntrusion"), ("S", "hield")]
    sp = c.width(" ", size)
    total = sum(c.width(h + t, size, h != "&") for h, t in words) + sp * (len(words) - 1)
    x = cx - total / 2
    for h, t in words:
        if h == "&":
            c.text(x, cy, "&", size, fill=mix(BG, MUTED, a), anchor="lm")
            x += c.width("&", size) + sp
            continue
        c.text(x, cy, h, size, fill=mix(BG, RED, a), bold=True, anchor="lm")
        x += c.width(h, size, True)
        c.text(x, cy, t, size, fill=mix(BG, MUTED, a), anchor="lm")
        x += c.width(t, size) + sp


def scene_title(c, t, dur):
    sc = 0.6 + 0.4 * seg(t, 0.0, 0.15)
    iris_logo(c, 640, 215, 200 * sc)
    fade_text(c, 640, 345, "IRIS", 92, seg(t, 0.12, 0.28), bold=True)
    acronym_line(c, 640, 412, 30, seg(t, 0.3, 0.45))
    fade_text(c, 640, 480, "Not you? Locked.", 38, seg(t, 0.55, 0.7), RED, bold=True)


def icon_eye(c, cx, cy, col):
    c.d.ellipse([(cx - 30) * S, (cy - 17) * S, (cx + 30) * S, (cy + 17) * S], outline=col, width=int(4 * S))
    c.circle(cx, cy, 9, fill=col)


def icon_open_lock(c, cx, cy, col):
    c.rect(cx - 20, cy - 4, 40, 30, fill=col, r=6)
    c.d.arc([(cx - 4) * S, (cy - 32) * S, (cx + 22) * S, (cy + 2) * S], 180, 360, fill=col, width=int(4 * S))
    c.line([(cx - 4, cy - 15), (cx - 4, cy - 4)], col, 4)


def icon_clock(c, cx, cy, col):
    c.circle(cx, cy, 26, outline=col, width=4)
    c.line([(cx, cy), (cx, cy - 15)], col, 4)
    c.line([(cx, cy), (cx + 11, cy + 6)], col, 4)


def scene_why(c, t, dur):
    fade_text(c, 640, 80, "Why it matters", 46, seg(t, 0.0, 0.08), bold=True)
    cards = [("Confidential data on screen", "One glance from the wrong person is a leak", icon_eye),
             ("Forgotten locks get \"hacked\"", "Teammates prank unlocked laptops. Today a joke, tomorrow a breach", icon_open_lock),
             ("Locking is manual", "A password only protects the moment you log in", icon_clock)]
    for i, (title, sub, icon) in enumerate(cards):
        p = seg(t, 0.14 + i * 0.25, 0.26 + i * 0.25)
        if p <= 0.01:
            continue
        x, y = 200 + (1 - p) * 120, 160 + i * 150
        c.rect(x, y, 880, 124, fill=mix(BG, PANEL, p), outline=mix(BG, LINE, p), r=22, width=2)
        c.circle(x + 70, y + 62, 40, fill=mix(BG, RED, p))
        icon(c, x + 70, y + 62, mix(BG, WHITE, p))
        c.text(x + 140, y + 44, title, 30, fill=mix(BG, TEXT, p), bold=True, anchor="lm")
        c.text(x + 140, y + 88, sub, 21, fill=mix(BG, MUTED, p), anchor="lm")


def scene_how(c, t, dur):
    fade_text(c, 640, 70, "It watches who's at the keyboard", 38, seg(t, 0.0, 0.1), bold=True)
    sx, sy, sw, sh = laptop(c, 640, 330, 600, 330)
    k = 1.55
    avatar(c, 640, 380, k)
    scan = (t * 3.2) % 1.0
    face_box(c, 640, 380, k, GREEN, "Prima", a=seg(t, 0.08, 0.16), scan=scan)
    for i, s in enumerate(["100% on-device", "No cloud", "No account"]):
        chip(c, 400 + i * 240, 590, s, seg(t, 0.35 + i * 0.16, 0.45 + i * 0.16))


def scene_intruder(c, t, dur):
    lt = seg(t, 0.7, 0.78)                      # laptop turns into the lock screen
    scr = mix((20, 22, 30), (10, 11, 15), lt)
    sx, sy, sw, sh = laptop(c, 640, 330, 600, 330, screen=scr, cam=RED if t > 0.1 else GREEN)
    if t < 0.74:
        # stranger walks in
        slide = seg(t, 0.04, 0.12)
        x = 640 + (1 - slide) * 260
        avatar(c, x, 385, 1.5, col=(150, 120, 120))
        a = seg(t, 0.1, 0.16)
        face_box(c, x, 385, 1.5, RED, "Not Prima", a=a)
        # countdown ring
        cd = clamp((t - 0.12) / 0.4)
        n = max(1, 3 - int(cd * 3)) if cd < 1 else 0
        if cd < 1 and a > 0:
            c.circle(1010, 190, 46, outline=LINE, width=6)
            c.d.arc([(1010 - 46) * S, (190 - 46) * S, (1010 + 46) * S, (190 + 46) * S], -90, -90 + 360 * (1 - cd),
                    fill=RED, width=int(6 * S))
            c.text(1010, 190, str(n), 40, fill=TEXT, bold=True)
        # speech bubble
        b = seg(t, 0.5, 0.56)
        if b > 0.01 and t < 0.7:
            c.rect(880, 470, 300, 70, fill=mix(BG, PANEL, b), outline=mix(BG, RED, b), r=18, width=2)
            c.text(1030, 505, "\"Nice try, you're not Prima.\"", 17, fill=mix(BG, TEXT, b), bold=True)
    else:
        lock_icon(c, 640, 310, 96)
        fade_text(c, 640, 395, "Locked", 40, seg(t, 0.74, 0.82), bold=True)
    fade_text(c, 640, 80, "Not you? Locked in about 3 seconds", 38, seg(t, 0.0, 0.1), bold=True)
    # camera flash
    fl = clamp(1 - abs(t - 0.62) / 0.03) if 0.59 < t < 0.65 else 0
    if fl > 0:
        c.rect(0, 0, W, H, fill=mix(BG, WHITE, fl))
    if 0.62 < t < 0.74:
        chip(c, 640, 590, "Photo saved", seg(t, 0.62, 0.66), col=RED, size=22)


def scene_report(c, t, dur):
    fade_text(c, 640, 90, "Welcome back, Prima", 44, seg(t, 0.0, 0.12), bold=True)
    fade_text(c, 640, 140, "While you were away:", 24, seg(t, 0.08, 0.2), MUTED)
    for i, (title, when, kind) in enumerate([("Someone tried to use your laptop", "Today 14:32", "photo"),
                                              ("You walked away. Screen locked.", "Today 13:05", "away")]):
        p = seg(t, 0.2 + i * 0.22, 0.34 + i * 0.22)
        if p <= 0.01:
            continue
        x, y = 250 + (1 - p) * 160, 195 + i * 175
        c.rect(x, y, 780, 150, fill=mix(BG, PANEL, p), outline=mix(BG, LINE, p), r=20, width=2)
        if kind == "photo":
            c.rect(x + 20, y + 20, 160, 110, fill=mix(BG, (40, 30, 34), p), outline=mix(BG, RED, p), r=12, width=3)
            c.d.pieslice([(x + 62) * S, (y + 82) * S, (x + 138) * S, (y + 158) * S], 180, 360,
                         fill=mix(BG, (150, 120, 120), p))
            c.circle(x + 100, y + 70, 24, fill=mix(BG, (150, 120, 120), p))
        else:
            c.circle(x + 100, y + 75, 40, fill=mix(BG, (50, 54, 70), p))
            lock_icon(c, x + 100, y + 75, 56, bg=mix(BG, (50, 54, 70), p), fg=mix(BG, TEXT, p))
        c.text(x + 210, y + 62, title, 25, fill=mix(BG, TEXT, p), bold=True, anchor="lm")
        c.text(x + 210, y + 100, when, 21, fill=mix(BG, MUTED, p), anchor="lm")


def scene_shoulder(c, t, dur):
    fade_text(c, 640, 52, "Someone looking over your shoulder?", 36, seg(t, 0.0, 0.1), bold=True)
    sx, sy, sw, sh = laptop(c, 640, 360, 760, 420)
    fake_content(c, sx, sy, sw, sh)
    # camera PIP with two faces
    pip = seg(t, 0.06, 0.16)
    if pip > 0.01:
        c.rect(30, 120, 210, 150, fill=mix(BG, PANEL, pip), outline=mix(BG, LINE, pip), r=14, width=2)
        c.text(135, 282, "Webcam view", 14, fill=mix(BG, MUTED, pip))
        avatar(c, 100, 225, 0.62, col=mix(BG, SKIN, pip))
        face_box(c, 100, 225, 0.62, GREEN, "Prima", a=pip)
        sec = seg(t, 0.22, 0.3)
        if sec > 0.01:
            avatar(c, 188, 218, 0.42, col=mix(BG, (150, 120, 120), sec))
            face_box(c, 188, 218, 0.42, RED, "2nd face", a=sec)
    # blur + popup
    b = seg(t, 0.34, 0.44) * (1 - seg(t, 0.84, 0.92))
    if b > 0.01:
        c.blur_region(sx, sy, sw, sh, 14 * b)
    out = seg(t, 0.86, 0.94)
    pa = seg(t, 0.38, 0.48) * (1 - out)
    if pa > 0.01:
        popup(c, 640, 360, 0.9 + 0.1 * seg(t, 0.38, 0.48), pa, pressed=1 if 0.74 <= t < 0.86 else None)
        move = seg(t, 0.54, 0.74)
        px, py = 930 + (640 - 930) * move, 560 + (392 - 560) * move       # tip lands on "Pause 15 min"
        if t > 0.54:
            cursor(c, px, py)
        if 0.74 <= t < 0.84:                                               # click ripple
            r = 8 + 40 * ((t - 0.74) / 0.1)
            c.circle(640, 392, r, outline=mix(RED, WHITE, 1 - (t - 0.74) / 0.1), width=3)
    done = seg(t, 0.9, 0.97)
    if done > 0.01:
        chip(c, 1010, 612, "|| Paused for 15 min", done, col=(255, 200, 40), size=20)


def scene_privacy(c, t, dur):
    fade_text(c, 640, 90, "Private by design", 46, seg(t, 0.0, 0.1), bold=True)
    rows = ["Face data never leaves your Mac", "No cloud. No account. No extra hardware",
            "Install with a simple download", "Register your face in under a minute"]
    for i, r in enumerate(rows):
        p = seg(t, 0.14 + i * 0.16, 0.24 + i * 0.16)
        if p <= 0.01:
            continue
        y = 215 + i * 92
        checkmark(c, 300, y, 24, p)
        c.text(350, y, r, 30, fill=mix(BG, TEXT, p), bold=True, anchor="lm")
    d = seg(t, 0.7, 0.8)
    if d > 0.01:
        c.rect(960, 250, 220, 130, fill=mix(BG, PANEL, d), outline=mix(BG, LINE, d), r=18, width=2)
        c.text(1070, 300, "IRIS", 24, fill=mix(BG, TEXT, d), bold=True)
        c.text(1070, 338, "IRIS.dmg  |  drag to Applications", 14, fill=mix(BG, MUTED, d))


def scene_outro(c, t, dur):
    iris_logo(c, 640, 215, 200)
    fade_text(c, 640, 345, "IRIS", 84, seg(t, 0.05, 0.25), bold=True)
    acronym_line(c, 640, 405, 26, seg(t, 0.15, 0.35))
    fade_text(c, 640, 470, "Your laptop. Only yours.", 36, seg(t, 0.35, 0.55), RED, bold=True)
    fade_text(c, 640, 590, "Built at the hackathon  |  Animated illustration of the real app", 17, seg(t, 0.55, 0.75), MUTED)


def scene_credits(c, t, dur):
    iris_logo(c, 640, 120, 100)
    fade_text(c, 640, 215, "Built by", 30, seg(t, 0.05, 0.2), MUTED)
    for i, name in enumerate(TEAM):
        p = seg(t, 0.15 + i * 0.14, 0.3 + i * 0.14)
        if p <= 0.01:
            continue
        y = 320 + i * 100
        c.rect(380, y - 38, 520, 76, fill=mix(BG, PANEL, p), outline=mix(BG, LINE, p), r=38, width=2)
        c.circle(430, y, 26, fill=mix(BG, RED, p))
        c.text(430, y, "".join(w[0] for w in name.split()[:2]), 20, fill=mix(BG, WHITE, p), bold=True)
        c.text(480, y, name, 32, fill=mix(BG, TEXT, p), bold=True, anchor="lm")
    fade_text(c, 640, 640, "IRIS  |  Hackathon project", 20, seg(t, 0.6, 0.8), MUTED)


SCENES = {f.__name__.replace("scene_", ""): f for f in
          (scene_title, scene_why, scene_how, scene_intruder, scene_report, scene_shoulder, scene_privacy, scene_outro, scene_credits)}


def caption(c, text, t_in_scene, dur):
    """Burned-in subtitles so it also works with the sound off. One sentence at a time."""
    parts = [p.strip() for p in text.replace("?", "?|").replace(".", ".|").split("|") if p.strip()]
    # "Not You? Locked." must stay together
    merged = []
    for p in parts:
        if merged and merged[-1].lower().endswith("not you?"):
            merged[-1] += " " + p
        else:
            merged.append(p)
    total = sum(len(p) for p in merged)
    acc = 0.0
    for p in merged:
        span = len(p) / total
        if acc <= t_in_scene < acc + span + 1e-6:
            words, lines, cur = p.split(), [], ""
            for w in words:
                if c.width(cur + " " + w, 24) > 1020 and cur:
                    lines.append(cur); cur = w
                else:
                    cur = (cur + " " + w).strip()
            lines.append(cur)
            h = 36 * len(lines) + 20
            c.rect(120, 706 - h, 1040, h, fill=(8, 9, 12), r=14)
            for i, ln in enumerate(lines):
                c.text(640, 706 - h + 28 + i * 36, ln, 24, fill=TEXT)
            return
        acc += span


# ---------------------------------------------------------------- audio
VOICE_DIR = ROOT / "assets" / "voice"


def synth(text, path, index=None):
    """Use the team's own recording (assets/voice/<n>*.m4a), loudness-normalised; fall back to `say`."""
    rec = sorted(VOICE_DIR.glob(f"{index + 1}[ -]*")) if index is not None and VOICE_DIR.exists() else []
    if rec:
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(rec[0]),
                        "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=9", "-ac", "1", "-ar", "44100",
                        "-c:a", "pcm_s16le", str(path)], check=True)
    else:
        subprocess.run(["say", "-v", VOICE, "-r", str(RATE), "-o", str(path), "--data-format=LEI16@22050",
                        VOICE_FX + text], check=True)
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16), w.getframerate()


BED_DB = -26.0      # background music level (RMS dBFS) when nobody is talking; ducks further under the voice


MUSIC_DIR = ROOT / "assets" / "music"


def load_music(n, rate):
    """The team's chosen royalty-free track (assets/music/*), looped/trimmed to n samples, mono."""
    files = sorted(f for f in MUSIC_DIR.glob("*") if f.suffix.lower() in (".mp3", ".m4a", ".wav")) if MUSIC_DIR.exists() else []
    if not files:
        return None
    out = Path(tempfile.mkdtemp()) / "music.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(files[0]), "-ac", "1",
                    "-ar", str(rate), "-c:a", "pcm_s16le", str(out)], check=True)
    with wave.open(str(out)) as w:
        m = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
    if len(m) < n:
        m = np.tile(m, int(np.ceil(n / len(m))))
    return m[:n]


def make_bed(n, rate, voice):
    """Royalty-free background: a soft synthesised pad + gentle arpeggio, generated here (no samples used)."""
    t = np.arange(n) / rate
    music = load_music(n, rate)
    if music is not None:
        bed = music / max(1e-9, np.sqrt(np.mean(music ** 2))) * 10 ** (BED_DB / 20)
        v = np.abs(voice.astype(np.float64)) / 32768.0
        k = int(0.25 * rate)
        env = np.convolve(v, np.ones(k) / k, mode="same")
        env = np.convolve(np.clip(env / 0.05, 0, 1), np.ones(int(0.4 * rate)) / int(0.4 * rate), mode="same")
        bed *= 1.0 - 0.55 * env
        fade = np.minimum(1, t / 1.5) * np.minimum(1, (t[-1] - t) / 4.0)
        return (bed * fade * 32768).astype(np.int32)
    bpm = 126.0
    beat = 60.0 / bpm
    bar = 4 * beat
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]          # Am  F  C  G
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)
    pad = np.zeros(n)
    arp = np.zeros(n)
    nbars = int(np.ceil(t[-1] / bar)) + 1
    for b in range(nbars):
        ch = chords[(b // 2) % 4]
        i0, i1 = int(b * bar * rate), min(n, int((b + 1) * bar * rate))
        if i0 >= n:
            break
        tt = t[i0:i1] - b * bar
        env = np.minimum(1, tt / 0.9) * np.minimum(1, (bar - tt) / 0.9 + 0.0)
        for m in ch:
            for det in (-0.12, 0.12):
                f = hz(m - 12) * 2 ** (det / 12)
                pad[i0:i1] += env * (np.sin(2 * np.pi * f * t[i0:i1]) + 0.25 * np.sin(4 * np.pi * f * t[i0:i1])) * 0.12
        # soft eighth-note arpeggio, slight swing-free
        seq = [ch[0], ch[2], ch[1] + 12, ch[2], ch[0] + 12, ch[2], ch[1] + 12, ch[2]]
        for k, m in enumerate(seq):
            st = b * bar + k * beat / 2
            j0 = int(st * rate)
            L = int(1.1 * rate)
            if j0 >= n:
                break
            j1 = min(n, j0 + L)
            tk = np.arange(j1 - j0) / rate
            f = hz(m + 12)
            arp[j0:j1] += (np.sin(2 * np.pi * f * tk) + 0.3 * np.sin(6 * np.pi * f * tk)) * np.exp(-tk * 7.0) * 0.6
    # upbeat groove: soft kick on every beat, offbeat hat, clap on 2 and 4, round bass on the root
    drums = np.zeros(n)
    rng = np.random.default_rng(7)
    for q in range(int(t[-1] / beat) + 1):
        st = q * beat
        j0 = int(st * rate)
        if j0 >= n:
            break
        ch = chords[(int(st // bar) // 2) % 4]
        tk = np.arange(min(n, j0 + int(0.4 * rate)) - j0) / rate
        kick = np.sin(2 * np.pi * (48 + 90 * np.exp(-tk * 28)) * tk) * np.exp(-tk * 11)
        drums[j0:j0 + len(tk)] += kick * 1.6
        bass = np.sin(2 * np.pi * hz(ch[0] - 24) * tk) * np.exp(-tk * 3.5)
        drums[j0:j0 + len(tk)] += bass * 0.55
        for off in (0.5,):                                                # chord stab on the offbeat: "jeng"
            s0 = j0 + int(off * beat * rate)
            if s0 < n:
                ts = np.arange(min(n, s0 + int(0.22 * rate)) - s0) / rate
                for m in ch:
                    f = hz(m)
                    saw = 2 * ((f * ts) % 1.0) - 1
                    drums[s0:s0 + len(ts)] += saw * np.exp(-ts * 14) * 0.16
                drums[s0:s0 + len(ts)] += np.sin(2 * np.pi * hz(ch[0] - 24) * ts) * np.exp(-ts * 9) * 0.5
        h0 = j0 + int(beat / 2 * rate)                                     # offbeat hat
        if h0 < n:
            th = np.arange(min(n, h0 + int(0.06 * rate)) - h0) / rate
            drums[h0:h0 + len(th)] += np.diff(rng.standard_normal(len(th) + 1)) * np.exp(-th * 70) * 0.6
        if q % 4 in (1, 3):                                               # clap
            tc = np.arange(min(n, j0 + int(0.15 * rate)) - j0) / rate
            drums[j0:j0 + len(tc)] += rng.standard_normal(len(tc)) * np.exp(-tc * 30) * 0.45
    d = int(0.33 * rate)                                         # light echo for space
    arp[d:] += 0.35 * arp[:-d]
    arp[2 * d:] += 0.15 * arp[:-2 * d]
    bed = pad * 0.6 + 0.7 * arp + 0.9 * drums
    bed /= max(1e-9, np.sqrt(np.mean(bed ** 2)))
    bed *= 10 ** (BED_DB / 20)
    # duck under speech
    v = np.abs(voice.astype(np.float64)) / 32768.0
    k = int(0.25 * rate)
    env = np.convolve(v, np.ones(k) / k, mode="same")
    env = np.convolve(np.clip(env / 0.05, 0, 1), np.ones(int(0.4 * rate)) / int(0.4 * rate), mode="same")
    bed *= 1.0 - 0.55 * env
    fade = np.minimum(1, t / 2.0) * np.minimum(1, (t[-1] - t) / 3.0)
    return (bed * fade * 32768).astype(np.int32)


def build(preview=False):
    tmp = Path(tempfile.mkdtemp())
    clips, rate = [], 44100
    for i, (text, _) in enumerate(SCRIPT):
        if text is None:
            data = np.zeros(0, np.int16)
        else:
            data, rate = synth(text, tmp / f"{i}.wav", i)
        clips.append(data)
    pad = [2.2, 1.0, 0.8, 1.0, 0.9, 1.0, 0.9, 1.6, 5.0]
    durs = [len(a) / rate + p for a, p in zip(clips, pad)]
    print("scene lengths:", [round(d, 1) for d in durs], "total", round(sum(durs), 1), "s")

    if preview:
        outdir = ROOT / "dist" / "preview"
        outdir.mkdir(parents=True, exist_ok=True)
        probes = {"title": [0.35, 0.95], "why": [0.35, 0.95], "how": [0.5, 0.9], "intruder": [0.35, 0.62, 0.85], "report": [0.7],
                  "shoulder": [0.3, 0.5, 0.78, 0.97], "privacy": [0.9], "outro": [0.8], "credits": [0.9]}
        for (text, name), dur in zip(SCRIPT, durs):
            for p in probes[name]:
                c = Canvas()
                SCENES[name](c, p, dur)
                if text:
                    caption(c, text, p, dur)
                c.frame().save(outdir / f"{name}_{int(p * 100):02d}.png")
        print("stills in", outdir)
        return

    audio = np.concatenate([np.concatenate([a, np.zeros(int((d - len(a) / rate) * rate), np.int16)])
                            for a, d in zip(clips, durs)])
    bed = make_bed(len(audio), rate, audio)
    audio = np.clip(audio.astype(np.int32) + bed, -32768, 32767).astype(np.int16)
    wav = tmp / "all.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(audio.tobytes())

    OUT.parent.mkdir(exist_ok=True)
    ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo",
                           "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav),
                           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(OUT)],
                          stdin=subprocess.PIPE)
    for (text, name), dur in zip(SCRIPT, durs):
        n = int(dur * FPS)
        for f in range(n):
            t = f / n
            c = Canvas()
            SCENES[name](c, t, dur)
            if text:
                caption(c, text, t, dur)
            ff.stdin.write(c.frame().tobytes())
        print("rendered", name, flush=True)
    ff.stdin.close()
    ff.wait()
    print("Saved", OUT, f"({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    build(preview="--preview" in sys.argv)

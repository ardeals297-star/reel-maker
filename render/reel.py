#!/usr/bin/env python3
"""Reel Maker: scene text -> short MP4 (kinetic typography or simple 2D scenes).

No AI model, no network calls, no secrets. Runs on a plain Linux box with
Python 3 + Pillow (with raqm, for Devanagari shaping) + ffmpeg.

Inputs:
  * workflow_dispatch: env REEL_PROMPT, REEL_STYLE, REEL_THEME, REEL_RATIO
  * issues (title starts with "reel:"): read from GITHUB_EVENT_PATH.
    Optional first lines: "style: typography", "theme: neon", "ratio: 1:1".
    Other body lines are scenes.
"""
import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import unicodedata

from PIL import Image, ImageDraw, ImageFont, features

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_LATIN = os.path.join(ROOT, "fonts", "NotoSans-Bold.ttf")
FONT_DEV = os.path.join(ROOT, "fonts", "NotoSansDevanagari-Bold.ttf")

FPS = 30
MAX_SCENES = 12
MAX_WORDS = 14
XFADE = 0.35       # seconds of crossfade between scenes
ANIM = 0.5         # seconds each word takes to animate in
WORD_GAP = 0.12    # stagger between words
LINE_H = 1.18

RATIOS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
STYLES = ("typography", "2d", "both-mixed", "explainer")
EXPLAINER_RE = re.compile(r"^\s*(hook|mistake|checklist|brand|views)\s*:", re.I)

THEMES = {
    "dark-gold": dict(top=(16, 14, 22), bottom=(46, 34, 12), text=(250, 245, 235),
                      accent=(255, 190, 60), panel=(0, 0, 0),
                      sky=((255, 214, 140), (255, 140, 90))),
    "neon": dict(top=(10, 6, 30), bottom=(40, 8, 62), text=(245, 245, 255),
                 accent=(0, 240, 255), panel=(0, 0, 0),
                 sky=((24, 10, 58), (110, 20, 130))),
    "pastel": dict(top=(255, 242, 246), bottom=(224, 238, 255), text=(70, 55, 95),
                   accent=(225, 90, 150), panel=(255, 255, 255),
                   sky=((200, 235, 255), (255, 228, 240))),
    "mono": dict(top=(250, 250, 250), bottom=(218, 218, 218), text=(20, 20, 20),
                 accent=(95, 95, 95), panel=(255, 255, 255),
                 sky=((240, 240, 240), (172, 172, 172))),
    "sunrise": dict(top=(38, 22, 70), bottom=(150, 48, 92), text=(255, 250, 240),
                    accent=(255, 222, 89), panel=(0, 0, 0),
                    sky=((255, 170, 110), (255, 236, 170))),
}
NIGHT_SKY = ((12, 14, 44), (44, 30, 84))

# Keyword -> feature. Hindi (Devanagari), Hinglish (Latin) and English.
# Matching is done on normalised tokens (nukta removed, NFC).
KEYWORDS = {
    "sun": "sun suraj dhoop subah savera sunrise morning din सूरज धूप सुबह सवेरा दिन",
    "moon": "raat rat chand chaand moon night रात चाँद चांद",
    "stars": "tara taare taron star stars sitare sitara तारा तारे सितारे सितारा",
    "clouds": "baadal badal cloud clouds बादल",
    "rain": "barish baarish rain बारिश बरसात",
    "mountains": "pahad parvat mountain mountains पहाड़ पर्वत",
    "trees": "ped jungle tree trees पेड़ जंगल",
    "water": "paani pani nadi samundar sagar sea ocean river water पानी नदी समंदर समुंदर सागर",
    "hearts": "dil pyaar pyar mohabbat love heart dosti प्यार मोहब्बत दिल",
    "city": "shehar sheher city building office sadak शहर",
    "mosque": "masjid mosque eid ramzan ramadan namaz रमजान नमाज ईद मस्जिद",
    "flowers": "phool gulab bagh flower flowers फूल गुलाब बाग",
}


def norm(s):
    s = unicodedata.normalize("NFC", s).replace("़", "")
    return s.lower().strip()


KEY_MAP = {}
for feat, words in KEYWORDS.items():
    for w in words.split():
        KEY_MAP[norm(w)] = feat

DEV_RE = re.compile("[ऀ-ॿ]")
_font_cache = {}


def font_for(word, size):
    dev = bool(DEV_RE.search(word))
    key = (dev, size)
    if key not in _font_cache:
        path = FONT_DEV if dev else FONT_LATIN
        _font_cache[key] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
    return _font_cache[key]


def latin(size):
    return font_for("a", size)


# ---------- easing and helpers ----------

def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def lerp(a, b, t):
    return a + (b - a) * t


def ease_out_cubic(p):
    p = clamp(p)
    return 1 - (1 - p) ** 3


def ease_out_back(p, s=1.70158):
    p = clamp(p)
    return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2


def ease_in_out(p):
    p = clamp(p)
    return 0.5 - 0.5 * math.cos(math.pi * p)


_grad_cache = {}


def gradient(top, bottom, W, H):
    key = (top, bottom, W, H)
    if key not in _grad_cache:
        im = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(im)
        for y in range(H):
            c = tuple(int(lerp(top[i], bottom[i], y / max(1, H - 1))) for i in range(3))
            d.line([(0, y), (W, y)], fill=c)
        _grad_cache[key] = im
    return _grad_cache[key].copy()


def paste_sprite(frame, sprite, x, y):
    frame.paste(sprite, (int(round(x)), int(round(y))), sprite)


def place(frame, sprite, cx, cy, scale=1.0, alpha=1.0, reveal=1.0, dx=0.0, dy=0.0):
    """Draw sprite centred on (cx, cy) with scale, alpha, left-to-right reveal."""
    sw, sh = sprite.size
    if reveal < 1.0:
        sprite = sprite.crop((0, 0, max(1, int(sw * reveal)), sh))
        x = cx + dx - sw / 2.0
    else:
        if abs(scale - 1.0) > 1e-3:
            sprite = sprite.resize((max(1, round(sw * scale)), max(1, round(sh * scale))), Image.BILINEAR)
        x = cx + dx - sprite.width / 2.0
    y = cy + dy - sprite.height / 2.0
    if alpha < 1.0:
        sprite = sprite.copy()
        sprite.putalpha(sprite.getchannel("A").point(lambda v: int(v * alpha)))
    paste_sprite(frame, sprite, x, y)


# ---------- text ----------

def wrap_words(words, size, maxw):
    sp = latin(size).getlength(" ")
    lines, cur, cw = [], [], 0.0
    for w in words:
        ww = font_for(w, size).getlength(w)
        add = ww if not cur else cw + sp + ww
        if cur and add > maxw:
            lines.append(cur)
            cur, cw = [w], ww
        else:
            cur.append(w)
            cw = add
    if cur:
        lines.append(cur)
    return lines


def layout_text(words, maxw, maxh, size_hi):
    for size in range(size_hi, 35, -4):
        lines = wrap_words(words, size, maxw)
        if len(lines) * size * LINE_H <= maxh:
            return size, lines
    return 36, wrap_words(words, 36, maxw)


def make_sprite(word, size, color):
    f = font_for(word, size)
    bb = f.getbbox(word, anchor="ls")
    pad = max(6, size // 8)
    w = bb[2] - bb[0] + 2 * pad
    h = bb[3] - bb[1] + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - bb[0], pad - bb[1]), word, font=f, fill=tuple(color) + (255,), anchor="ls")
    # ink centre relative to word origin (left, baseline)
    return im, (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0


def text_block(words, W, H, maxw, maxh, size_hi, text_col, accent):
    """Returns list of items (sprite, cx, cy, word_index, color) and block size."""
    size, lines = layout_text(words, maxw, maxh, size_hi)
    sp = latin(size).getlength(" ")
    lh = size * LINE_H
    total_h = len(lines) * lh
    top = H / 2.0 - total_h / 2.0
    # emphasis = longest word (last one on a tie)
    emph = max(range(len(words)), key=lambda i: (len(words[i]), i))
    items, widths = [], []
    idx = 0
    for li, line in enumerate(lines):
        lw = sum(font_for(w, size).getlength(w) for w in line) + sp * (len(line) - 1)
        widths.append(lw)
        x = W / 2.0 - lw / 2.0
        baseline = top + li * lh + size * 0.95
        for w in line:
            col = accent if idx == emph else text_col
            sprite, ccx, ccy = make_sprite(w, size, col)
            f = font_for(w, size)
            items.append(dict(sprite=sprite, cx=x + ccx, cy=baseline + ccy, idx=idx))
            x += f.getlength(w) + sp
            idx += 1
    return items, max(widths) if widths else 0, total_h


# ---------- scenes ----------

class Scene:
    def __init__(self, n, text, style):
        self.n = n
        self.words = text.split()[:MAX_WORDS]
        self.text = " ".join(self.words)
        self.style = style
        self.dur = min(3.5, max(2.5, 1.6 + 0.3 * len(self.words)))
        self.start = 0.0
        self.feats = detect_feats(self.text)
        self.items = None
        self.deco = None


def detect_feats(text):
    feats = set()
    for tok in re.split(r"[\s.,!?;:।|\-—\"'()\[\]*#]+", text):
        t = norm(tok)
        if t in KEY_MAP:
            feats.add(KEY_MAP[t])
    if not feats:
        feats = {"sun", "mountains", "trees"}
    return feats


def prep_typography(sc, ctx):
    W, H, th = ctx["W"], ctx["H"], ctx["theme"]
    size_hi = int(min(W, H) * 0.21)
    items, _, _ = text_block(sc.words, W, H, int(W * 0.86), int(H * 0.72), size_hi,
                             th["text"], th["accent"])
    sc.items = items
    # faint accent disc for depth
    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    r = min(W, H) * 0.55
    rnd = random.Random(sc.n * 7 + 3)
    cx = W * (0.2 + 0.6 * rnd.random())
    cy = H * (0.25 + 0.5 * rnd.random())
    ImageDraw.Draw(deco).ellipse((cx - r, cy - r, cx + r, cy + r), fill=th["accent"] + (34,))
    sc.deco = deco


KINDS = ["slam", "slide", "mask", "drop"]


def render_typography(sc, t, ctx):
    W, H = ctx["W"], ctx["H"]
    frame = ctx["base"].copy()
    frame.paste(sc.deco, (0, 0), sc.deco)
    kind = KINDS[sc.n % len(KINDS)]
    for it in sc.items:
        local = t - it["idx"] * WORD_GAP
        if local < 0:
            continue
        p = clamp(local / ANIM)
        i = it["idx"]
        scale, alpha, reveal, dx, dy = 1.0, 1.0, 1.0, 0.0, 0.0
        if kind == "slam":
            scale = lerp(2.2, 1.0, ease_out_back(p))
            alpha = min(1.0, p * 3)
        elif kind == "slide":
            dx = (1 - ease_out_cubic(p)) * W * 0.6 * (1 if i % 2 == 0 else -1)
            alpha = min(1.0, p * 3)
        elif kind == "mask":
            reveal = max(0.001, ease_out_cubic(p))
        elif kind == "drop":
            dy = -(1 - ease_out_cubic(p)) * H * 0.12
            scale = lerp(1.2, 1.0, ease_out_cubic(p))
            alpha = min(1.0, p * 3)
        if alpha <= 0.01 or reveal <= 0.01:
            continue
        place(frame, it["sprite"], it["cx"], it["cy"], scale=scale, alpha=alpha, reveal=reveal, dx=dx, dy=dy)
    return frame


# ---- 2D scene drawing ----

def ridge(W, H, base, amp, k1, k2, phase, speed, t, step=12):
    pts = []
    for x in range(-step, W + 3 * step, step):
        u = x / float(W)
        ph = 2 * math.pi * speed * t
        y = base - amp * (0.6 * math.sin(2 * math.pi * k1 * u + phase + ph)
                          + 0.4 * math.sin(2 * math.pi * k2 * u + 2 * phase + ph * 0.5))
        pts.append((x, y))
    pts += [(W + 3 * step, H + 4), (-step, H + 4)]
    return pts


def cloud(d, cx, cy, s, a=235):
    col = (255, 255, 255, a)
    for dx, dy, rx, ry in [(-0.45, 0.1, 0.35, 0.22), (-0.1, -0.05, 0.42, 0.32),
                           (0.3, 0.05, 0.38, 0.26), (0.0, 0.12, 0.62, 0.2)]:
        d.ellipse((cx + (dx - rx) * s, cy + (dy - ry) * s, cx + (dx + rx) * s, cy + (dy + ry) * s), fill=col)


def tree(d, x, base, h, sway, S):
    tw = 14 * S
    d.rectangle((x - tw / 2, base - h * 0.45, x + tw / 2, base), fill=(84, 52, 32, 255))
    d.ellipse((x + sway - h * 0.3, base - h * 1.0, x + sway + h * 0.3, base - h * 0.35), fill=(18, 82, 48, 255))


def flower(d, x, base, h, col, S, t, phase):
    sway = math.sin(t * 1.5 + phase) * 6 * S
    top_x, top_y = x + sway, base - h
    d.line([(x, base), (top_x, top_y)], fill=(40, 120, 60, 255), width=max(2, int(4 * S)))
    r = 14 * S
    for k in range(5):
        a = 2 * math.pi * k / 5 + t * 0.3
        px, py = top_x + math.cos(a) * r, top_y + math.sin(a) * r
        d.ellipse((px - r * 0.6, py - r * 0.6, px + r * 0.6, py + r * 0.6), fill=col + (255,))
    d.ellipse((top_x - r * 0.4, top_y - r * 0.4, top_x + r * 0.4, top_y + r * 0.4), fill=(255, 220, 90, 255))


def heart(d, cx, cy, r, col):
    pts = []
    for i in range(40):
        a = 2 * math.pi * i / 40
        x = 16 * math.sin(a) ** 3
        y = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
        pts.append((cx + x * r / 17.0, cy + y * r / 17.0))
    d.polygon(pts, fill=col)


def crescent(im, cx, cy, R):
    size = int(2 * R + 4)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse((2, 2, 2 + 2 * R, 2 + 2 * R), fill=(250, 246, 225, 255))
    ox, oy = 2 + R + R * 0.42, 2 + R - R * 0.12
    ld.ellipse((ox - R * 0.9, oy - R * 0.9, ox + R * 0.9, oy + R * 0.9), fill=(0, 0, 0, 0))
    im.paste(layer, (int(cx - R - 2), int(cy - R - 2)), layer)


def mosque(d, im, cx, base, S):
    white = (244, 240, 230, 255)
    d.rectangle((cx - 120 * S, base - 150 * S, cx + 120 * S, base), fill=white)
    d.ellipse((cx - 105 * S, base - 330 * S, cx + 105 * S, base - 120 * S), fill=white)
    for mx in (-175, 175):
        x = cx + mx * S
        d.rectangle((x - 16 * S, base - 330 * S, x + 16 * S, base), fill=white)
        d.ellipse((x - 26 * S, base - 360 * S, x + 26 * S, base - 310 * S), fill=white)
    crescent(im, cx, base - 372 * S, 26 * S)


def draw_scene_bg(im, sc, t, W, H, S, seed):
    d = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(seed)
    feats = sc.feats
    night = ("moon" in feats or "stars" in feats) and "sun" not in feats
    # stars
    if "stars" in feats or night:
        for i in range(70):
            x = rnd.random() * W
            y = rnd.random() * H * 0.5
            r = (1.5 + rnd.random() * 2.5) * S
            tw = 0.5 + 0.5 * math.sin(2 * math.pi * (t * 0.8 + i * 0.37))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 240, int(110 + 120 * tw)))
    # sun rising from behind the hills
    if "sun" in feats:
        p = ease_in_out(min(1.0, t / 2.2))
        cx, cy = W * 0.5, lerp(H * 0.62, H * 0.2, p)
        R = 120 * S
        for mul, a in [(2.3, 35), (1.8, 55), (1.4, 90)]:
            r = R * mul
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 220, 120, a))
        d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=(255, 214, 80, 255))
    if "moon" in feats and "sun" not in feats:
        crescent(im, W * 0.76, H * 0.2, 105 * S)
    # clouds drift (parallax)
    if "clouds" in feats or "rain" in feats:
        for k, (y0, sc_, v) in enumerate([(0.13, 1.0, 0.012), (0.3, 0.75, 0.02)]):
            bw = 320 * S * sc_
            x = ((W * (0.25 + 0.5 * k) + v * W * t) % (W + bw)) - bw / 2
            cloud(d, x, H * y0, 160 * S * sc_, a=160 if night else 230)
    # far and near hills (parallax), tall peaks for mountains
    amp = (0.22 if "mountains" in feats else 0.1) * H
    far_col = (120, 110, 170, 255) if not night else (60, 58, 110, 255)
    d.polygon(ridge(W, H, H * 0.6, amp, 1.2, 2.6, 0.7, 0.004, t), fill=far_col)
    d.polygon(ridge(W, H, H * 0.68, amp * 0.6, 1.6, 3.1, 2.0, 0.01, t), fill=(70, 96, 140, 255) if not night else (40, 46, 90, 255))
    # ground band
    if "water" in feats:
        d.rectangle((0, H * 0.78, W, H), fill=(38, 118, 186, 255))
        for row in range(7):
            y = H * 0.8 + row * H * 0.03
            pts = [(x, y + 5 * S * math.sin(x / (40 * S) + t * 2 + row)) for x in range(0, W + 20, 20)]
            d.line(pts, fill=(160, 215, 240, 170), width=max(2, int(3 * S)))
    else:
        d.polygon(ridge(W, H, H * 0.8, 0.035 * H, 2.0, 3.0, 1.0, 0.0, 0), fill=(96, 164, 102, 255))
        d.rectangle((0, H * 0.84, W, H), fill=(66, 130, 80, 255))
    if "city" in feats:
        x = -20.0
        base = H * 0.8
        while x < W + 20:
            bw = rnd.randint(80, 150) * S
            bh = rnd.randint(200, 420) * S
            d.rectangle((x, base - bh, x + bw, base), fill=(46, 50, 88, 255) if not night else (28, 30, 60, 255))
            wy = base - bh + 30 * S
            while wy < base - 30 * S:
                wx = x + 14 * S
                while wx < x + bw - 24 * S:
                    if rnd.random() < 0.45:
                        d.rectangle((wx, wy, wx + 14 * S, wy + 18 * S), fill=(255, 220, 120, 230))
                    wx += 28 * S
                wy += 40 * S
            x += bw + rnd.randint(0, 18) * S
    if "mosque" in feats:
        mosque(d, im, W * 0.5, H * 0.8, S * 0.9)
    if "trees" in feats:
        for k in range(5):
            x = W * (0.06 + 0.22 * k) + (k % 2) * 18 * S
            tree(d, x, H * 0.86, (150 + 40 * (k % 3)) * S, math.sin(t * 1.2 + k) * 5 * S, S)
    if "flowers" in feats:
        for k in range(9):
            x = W * (0.05 + 0.11 * k)
            col = [(255, 120, 160), (255, 220, 90), (250, 140, 90)][k % 3]
            flower(d, x, H * (0.9 + 0.03 * (k % 2)), (110 + 30 * (k % 3)) * S, col, S, t, k)
    if "rain" in feats:
        for k in range(70):
            x = rnd.random() * W
            y0 = rnd.random() * H
            y = (y0 + t * H * 1.1) % H
            d.line([(x, y), (x - 6 * S, y + 30 * S)], fill=(210, 225, 255, 170), width=max(1, int(2 * S)))
    if "hearts" in feats:
        for k in range(9):
            x = W * (0.08 + 0.105 * k) + math.sin(t + k) * 12 * S
            y = (H * rnd.random() - t * H * 0.08 * (0.7 + 0.1 * k)) % H
            heart(d, x, y, (26 + 8 * (k % 3)) * S, (255, 92, 130, 230))
    return im


def prep_2d(sc, ctx):
    W, H, th = ctx["W"], ctx["H"], ctx["theme"]
    size_hi = int(min(W, H) * 0.12)
    maxw, maxh = int(W * 0.8), int(H * 0.34)
    items, bw, bh = text_block(sc.words, W, H, maxw, maxh, size_hi, th["text"], th["accent"])
    sc.items = items
    sc.block = (bw, bh)


def render_2d(sc, t, ctx):
    W, H, th, S = ctx["W"], ctx["H"], ctx["theme"], ctx["S"]
    night = ("moon" in sc.feats or "stars" in sc.feats) and "sun" not in sc.feats
    top, bottom = NIGHT_SKY if night else th["sky"]
    im = gradient(top, bottom, W, H)
    draw_scene_bg(im, sc, t, W, H, S, seed=sc.n * 131 + 7)
    d = ImageDraw.Draw(im, "RGBA")
    # text panel, fades in, sits in the middle band
    bw, bh = sc.block
    pad = 0.05 * min(W, H)
    cx, cy = W / 2.0, H * 0.5
    fade = ease_out_cubic(t / 0.4)
    pa = int(175 * fade)
    if pa > 0:
        d.rounded_rectangle((cx - bw / 2 - pad, cy - bh / 2 - pad, cx + bw / 2 + pad, cy + bh / 2 + pad),
                            radius=int(0.04 * min(W, H)), fill=th["panel"] + (pa,))
    for it in sc.items:
        local = t - it["idx"] * WORD_GAP
        if local < 0:
            continue
        p = clamp(local / ANIM)
        alpha = min(1.0, p * 2.5)
        dy = (1 - ease_out_cubic(p)) * H * 0.03
        if alpha <= 0.01:
            continue
        place(im, it["sprite"], it["cx"], it["cy"], alpha=alpha, dy=dy)
    return im


# ---------- job loading ----------

META_RE = re.compile(r"^(style|theme|ratio)\s*[:=]\s*(.+)$", re.I)


def form_prompt_section(body):
    """Issue forms send the answers under '### <Label>' headings.

    If the body has a '### Prompt' heading, keep only the lines under it.
    A plain (non-form) issue body is returned unchanged.
    """
    lines = body.split("\n")
    if not any(l.strip().lower() == "### prompt" for l in lines):
        return body
    out, keep = [], False
    for l in lines:
        s = l.strip()
        if s.startswith("### "):
            keep = s.lower() == "### prompt"
            continue
        if keep:
            out.append(l)
    return "\n".join(out)


def load_job():
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    job = dict(style="typography", theme="dark-gold", ratio="9:16", lines=[], source="dispatch", title="")
    if event == "issues":
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            ev = json.load(fh)
        issue = ev["issue"]
        title = (issue.get("title") or "").strip()
        if not title.lower().startswith("reel:"):
            raise SystemExit("issue title does not start with reel:")
        job["source"] = "issue"
        job["title"] = title
        body = form_prompt_section((issue.get("body") or "").replace("\r", ""))
        scene_lines = []
        explicit_style = False
        for raw in body.split("\n"):
            line = raw.strip()
            if not line or line == "_No response_":
                continue
            m = META_RE.match(line)
            if m and not scene_lines:
                key, val = m.group(1).lower(), m.group(2).strip().lower()
                job[key] = val
                explicit_style = explicit_style or key == "style"
                continue
            line = re.sub(r"^([-*+]|\d+[.)])\s+", "", line)
            scene_lines.append(line)
        if not scene_lines:
            scene_lines = [title[5:].strip()]
        job["lines"] = scene_lines
        job["explicit_style"] = explicit_style
    else:
        job["lines"] = [os.environ.get("REEL_PROMPT", "")]
        job["style"] = os.environ.get("REEL_STYLE", "typography").strip().lower()
        job["theme"] = os.environ.get("REEL_THEME", "dark-gold").strip().lower()
        job["ratio"] = os.environ.get("REEL_RATIO", "9:16").strip()
        job["explicit_style"] = bool(os.environ.get("REEL_STYLE", "").strip())
    if not job["explicit_style"] and any(EXPLAINER_RE.match(l) for l in "\n".join(job["lines"]).split("\n")):
        job["style"] = "explainer"
    if job["style"] not in STYLES:
        print(f"style '{job['style']}' not known, using typography")
        job["style"] = "typography"
    if job["theme"] not in THEMES:
        print(f"theme '{job['theme']}' not known, using dark-gold")
        job["theme"] = "dark-gold"
    if job["ratio"] not in RATIOS:
        print(f"ratio '{job['ratio']}' not known, using 9:16")
        job["ratio"] = "9:16"
    if job["style"] == "explainer":
        # explainer keeps the raw lines; its own parser splits hook, mistake, checklist and brand
        job["ratio"] = "9:16"
        job["texts"] = [l for l in job["lines"] if l.strip()]
        return job
    texts = []
    for line in job["lines"]:
        for part in line.split("|"):
            part = " ".join(part.split())
            if part:
                texts.append(part)
    if len(texts) > MAX_SCENES:
        print(f"too many scenes ({len(texts)}), keeping first {MAX_SCENES}")
        texts = texts[:MAX_SCENES]
    job["texts"] = texts
    return job


def build_scenes(job):
    scenes = []
    for n, text in enumerate(job["texts"]):
        if job["style"] == "both-mixed":
            style = "typography" if n % 2 == 0 else "2d"
        else:
            style = job["style"]
        scenes.append(Scene(n, text, style))
    t = 0.0
    for sc in scenes:
        sc.start = t
        t += sc.dur
    return scenes, t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview", default="")
    ap.add_argument("--plan-only", action="store_true")
    args = ap.parse_args()

    if not features.check("raqm"):
        print("ERROR: Pillow was built without raqm, Devanagari shaping would be wrong")
        return 3
    job = load_job()
    if not job["texts"]:
        print("ERROR: no scene text found")
        return 2
    if job["style"] == "explainer":
        import explainer
        print("explainer style is always 9:16 (1080x1920)")
        return explainer.run(job["lines"], args.out, plan_only=args.plan_only)
    W, H = RATIOS[job["ratio"]]
    scenes, total = build_scenes(job)
    theme = THEMES[job["theme"]]
    S = W / 1080.0
    ctx = dict(W=W, H=H, theme=theme, S=S, base=gradient(theme["top"], theme["bottom"], W, H))
    for sc in scenes:
        if sc.style == "typography":
            prep_typography(sc, ctx)
        else:
            prep_2d(sc, ctx)
    print(f"scenes={len(scenes)} style={job['style']} theme={job['theme']} ratio={job['ratio']} "
          f"duration={total:.1f}s size={W}x{H}")
    for sc in scenes:
        print(f"  [{sc.n + 1}] {sc.style:10s} {sc.dur:.1f}s feats={sorted(sc.feats)} text={sc.text}")
    if args.plan_only:
        return 0

    def frame_at(tt):
        k = 0
        for i, sc in enumerate(scenes):
            if tt >= sc.start:
                k = i
        sc = scenes[k]
        local = tt - sc.start
        render = render_typography if sc.style == "typography" else render_2d
        cur = render(sc, local, ctx)
        if local < XFADE:
            a = ease_in_out(local / XFADE)
            if k > 0:
                prev = scenes[k - 1]
                prev_render = render_typography if prev.style == "typography" else render_2d
                pf = prev_render(prev, prev.dur + local, ctx)
                cur = Image.blend(pf, cur, a)
            else:
                cur = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), cur, a)
        return cur

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an",
           "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nframes = int(round(total * FPS))
    preview_at = {}
    if args.preview:
        os.makedirs(args.preview, exist_ok=True)
        for sc in scenes:
            preview_at[round((sc.start + 0.45 * sc.dur) * FPS)] = sc.n + 1
            preview_at[round((sc.start + 0.05 * sc.dur) * FPS)] = sc.n + 1
    for f in range(nframes):
        img = frame_at(f / FPS).convert("RGB")
        if f in preview_at:
            img.save(os.path.join(args.preview, f"scene{preview_at[f]:02d}_f{f:04d}.png"))
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        print("ERROR: ffmpeg failed")
        return 4
    print(f"wrote {args.out} frames={nframes} seconds={nframes / FPS:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

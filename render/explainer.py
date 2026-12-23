"""Explainer style for Reel Maker: a dark-gold motion-graphics explainer from a short text prompt.

Sections, in order: hook screen, one card per mistake (BEFORE -> AFTER), a checklist,
and a brand end card. Everything is drawn in code with Pillow: no photos, no AI, no network.
Fonts: Anton (titles, OFL), Noto Sans Bold (body, OFL), Noto Serif (brand, OFL),
Noto Sans Devanagari Bold (Hindi text, OFL).

Prompt lines (keys are case-insensitive, missing parts are skipped):
  hook: Why your reels are *not getting* views?      (*...* words are red; else last 2 words)
  views: 163 views                                  (optional pill above the hook)
  mistake: A slow start | before: ... | note: ... | after: ... | fix: ...
  checklist: Hook first - Cut the greeting | Cut with rhythm - Change the shot
  brand: NOOR EDITS | Edits that hold attention | FOLLOW | for your next editing tip
"""
import math
import os
import random
import re
import subprocess

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_TITLE = os.path.join(ROOT, "fonts", "Anton-Regular.ttf")
FONT_BODY = os.path.join(ROOT, "fonts", "NotoSans-Bold.ttf")
FONT_SERIF = os.path.join(ROOT, "fonts", "NotoSerif-Regular.ttf")
FONT_DEV = os.path.join(ROOT, "fonts", "NotoSansDevanagari-Bold.ttf")

W, H = 1080, 1920
FPS = 30
XFADE = 0.4
MAX_MISTAKES = 5
MAX_CHECK = 5
CARD_X, CARD_Y, CARD_W, CARD_H = 150, 520, 780, 830

GOLD = (232, 189, 92)
GOLD_HI = (255, 232, 170)
GOLD_DIM = (120, 95, 50)
RED = (238, 72, 80)
YELLOW = (255, 206, 90)
CREAM = (250, 246, 236)
MUTED = (196, 184, 158)
INK = (14, 11, 8)
BOKEH = [(255, 170, 80), (255, 214, 130), (255, 120, 90), (120, 170, 255), (200, 130, 255), (255, 240, 200)]

DEV_RE = re.compile("[ऀ-ॿ]")
LH = {"title": 1.0, "body": 1.2, "serif": 1.15}


# ---------- small helpers ----------

def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def lerp(a, b, t):
    return a + (b - a) * t


def prog(t, t0, dur):
    return clamp((t - t0) / float(dur))


def ease_out(p):
    p = clamp(p)
    return 1 - (1 - p) ** 3


def ease_back(p, s=1.70158):
    p = clamp(p)
    return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2


def ease_io(p):
    p = clamp(p)
    return 0.5 - 0.5 * math.cos(math.pi * p)


_fonts = {}


def font(kind, size, text=""):
    if DEV_RE.search(text):
        path = FONT_DEV
    elif kind == "title":
        path = FONT_TITLE
    elif kind == "serif":
        path = FONT_SERIF
    else:
        path = FONT_BODY
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
    return _fonts[key]


def adv(kind, size, word, ls=0):
    return font(kind, size, word).getlength(word) + ls * max(0, len(word) - 1)


def gap(kind, size):
    return font(kind, size, "a").getlength(" ")


def line_width(pairs, kind, size, ls=0):
    if not pairs:
        return 0.0
    return sum(adv(kind, size, w, ls) for w, _ in pairs) + gap(kind, size) * (len(pairs) - 1)


def cap_height(kind, size):
    bb = font(kind, size, "H").getbbox("H", anchor="ls")
    return -bb[1]


def wrap(pairs, kind, size, maxw, ls=0):
    lines, cur = [], []
    for p in pairs:
        if cur and line_width(cur + [p], kind, size, ls) > maxw:
            lines.append(cur)
            cur = [p]
        else:
            cur.append(p)
    if cur:
        lines.append(cur)
    return lines


def fit(pairs, kind, size_hi, size_lo, maxw, maxh, ls=0):
    size = size_hi
    while True:
        lines = wrap(pairs, kind, size, maxw, ls)
        ok = (len(lines) * size * LH[kind] <= maxh
              and all(line_width(l, kind, size, ls) <= maxw for l in lines))
        if ok or size <= size_lo:
            return size, lines
        size -= 4


def text_sprite(word, kind, size, color, ls=0):
    """Word as an RGBA sprite whose centre is its ink centre.

    Returns (sprite, ink_cx, ink_cy) with the ink centre relative to the origin (left, baseline).
    """
    f = font(kind, size, word)
    pad = size // 5 + 4
    if ls:
        xs, x = [], 0.0
        for ch in word:
            xs.append((ch, x))
            x += f.getlength(ch) + ls
    else:
        xs = [(word, 0.0)]
    bbs = [f.getbbox(ch, anchor="ls") for ch, _ in xs]
    xmin = min(x + bb[0] for (_, x), bb in zip(xs, bbs))
    xmax = max(x + bb[2] for (_, x), bb in zip(xs, bbs))
    ymin = min(bb[1] for bb in bbs)
    ymax = max(bb[3] for bb in bbs)
    w = int(math.ceil(xmax - xmin)) + 2 * pad
    h = int(math.ceil(ymax - ymin)) + 2 * pad
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox, oy = pad - xmin, pad - ymin
    for ch, x in xs:
        d.text((ox + x, oy), ch, font=f, fill=tuple(color) + (255,), anchor="ls")
    return im, (xmin + xmax) / 2.0, (ymin + ymax) / 2.0


def layout_block(lines, kind, size, cx, cy, ls=0, align="c", x_left=0.0):
    """Lines of (word, colour) pairs -> list of word items, centred on (cx, cy) or left at x_left."""
    lh = size * LH[kind]
    top = cy - len(lines) * lh / 2.0
    cap = cap_height(kind, size)
    items = []
    for li, line in enumerate(lines):
        base = top + li * lh + lh / 2.0 + cap / 2.0
        lw = line_width(line, kind, size, ls)
        x = cx - lw / 2.0 if align == "c" else x_left
        for w, col in line:
            sp, rx, ry = text_sprite(w, kind, size, col, ls)
            items.append(dict(sp=sp, cx=x + rx, cy=base + ry, t0=0.0))
            x += adv(kind, size, w, ls) + gap(kind, size)
    return items


def put(frame, sp, cx, cy, scale=1.0, alpha=1.0, dx=0.0, dy=0.0):
    if alpha <= 0.004:
        return
    if abs(scale - 1.0) > 0.002:
        sp = sp.resize((max(1, round(sp.width * scale)), max(1, round(sp.height * scale))), Image.BILINEAR)
    if alpha < 0.996:
        sp = sp.copy()
        sp.putalpha(sp.getchannel("A").point(lambda v: int(v * alpha)))
    frame.paste(sp, (int(round(cx + dx - sp.width / 2.0)), int(round(cy + dy - sp.height / 2.0))), sp)


def anim(frame, it, t, t0, dur=0.5, rise=40, scale_from=1.0, mul=1.0):
    p = prog(t, t0, dur)
    if p <= 0:
        return
    e = ease_out(p)
    sc = lerp(scale_from, 1.0, ease_back(p)) if scale_from != 1.0 else 1.0
    put(frame, it["sp"], it["cx"], it["cy"], scale=sc, alpha=e * mul, dy=(1 - e) * rise)


def stagger(items, t0, step):
    for i, it in enumerate(items):
        it["t0"] = t0 + i * step
    return items


def vgrad(w, h, top, bottom):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        k = y / float(max(1, h - 1))
        d.line([(0, y), (w, y)], fill=tuple(int(lerp(top[i], bottom[i], k)) for i in range(3)))
    return im


def glow_base(cx, cy, rx, ry, peak, colour):
    """Dark gradient with a soft warm glow. The glow is computed small and upscaled (smooth, fast)."""
    base = vgrad(W, H, (24, 19, 12), (7, 6, 5))
    small = Image.new("L", (108, 192))
    px = small.load()
    for y in range(192):
        for x in range(108):
            X, Y = (x + 0.5) * W / 108.0, (y + 0.5) * H / 192.0
            d = math.hypot((X - cx) / rx, (Y - cy) / ry)
            px[x, y] = int(255 * peak * max(0.0, 1 - d) ** 1.5)
    mask = small.resize((W, H), Image.BICUBIC)
    return Image.composite(Image.new("RGB", (W, H), colour), base, mask)


def bokeh_layer(size, seed, n, box, blur, rmin=14, rmax=70):
    rnd = random.Random(seed)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    for _ in range(n):
        x = rnd.uniform(x0, x1)
        y = rnd.uniform(y0, y1)
        r = rnd.uniform(rmin, rmax)
        col = rnd.choice(BOKEH)
        d.ellipse((x - r, y - r, x + r, y + r), fill=col + (rnd.randint(50, 150),))
    return layer.filter(ImageFilter.GaussianBlur(blur))


def rounded_mask(w, h, radius):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    return m


def pill(w, h, fill, text, color, size=28, ls=3, outline=None):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=tuple(fill) + (255,),
                        outline=outline, width=2 if outline else 0)
    sp, _, _ = text_sprite(text, "body", size, color, ls)
    im.alpha_composite(sp, dest=(int(w / 2 - sp.width / 2), int(h / 2 - sp.height / 2)))
    return im


def gold_pill(w, h, text):
    grad = vgrad(w, h, GOLD_HI, (196, 150, 62)).convert("RGBA")
    grad.putalpha(rounded_mask(w, h, h // 2))
    sp, _, _ = text_sprite(text, "body", 40, INK, ls=5)
    grad.alpha_composite(sp, dest=(int(w / 2 - sp.width / 2), int(h / 2 - sp.height / 2)))
    return grad


def partial_line(d, pts, p, fill, width):
    if p <= 0 or len(pts) < 2:
        return
    lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(lens) * clamp(p)
    out, acc = [pts[0]], 0.0
    for i, L in enumerate(lens):
        if acc + L <= total:
            out.append(pts[i + 1])
            acc += L
        else:
            f = (total - acc) / L if L > 0 else 0.0
            out.append((lerp(pts[i][0], pts[i + 1][0], f), lerp(pts[i][1], pts[i + 1][1], f)))
            break
    if len(out) >= 2:
        d.line(out, fill=fill, width=width, joint="curve")


def shimmer(sp, pos):
    """Gold text with a light band sweeping across. pos runs 0 -> 1."""
    w, h = sp.size
    band = Image.new("L", (w, h), 0)
    x = -0.4 * w + pos * 1.8 * w
    bw = 0.22 * w
    ImageDraw.Draw(band).polygon([(x, 0), (x + bw, 0), (x + bw - 0.25 * h, h), (x - 0.25 * h, h)], fill=255)
    band = band.filter(ImageFilter.GaussianBlur(max(2, w // 40)))
    mask = ImageChops.multiply(sp.getchannel("A"), band)
    out = sp.copy()
    hl = Image.new("RGBA", (w, h), GOLD_HI + (255,))
    hl.putalpha(mask.point(lambda v: int(v * 0.85)))
    out.alpha_composite(hl)
    return out


def spinner(frame, cx, cy, ang, alpha, r=46, width=9):
    size = 2 * r + 30
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    c = size / 2.0
    d.ellipse((c - r, c - r, c + r, c + r), outline=(255, 255, 255, 40), width=width)
    d.arc((c - r, c - r, c + r, c + r), start=ang, end=ang + 270, fill=GOLD + (255,), width=width)
    put(frame, layer, cx, cy, alpha=alpha)


# ---------- parsing ----------

KNOWN = {"hook", "views", "mistake", "before", "note", "caption", "after", "fix", "title",
         "checklist", "brand", "style", "theme", "ratio"}
LINE_RE = re.compile(r"^\s*([A-Za-z][A-Za-z ]{0,20}?)\s*(\d{1,2})?\s*[:=]\s*(.*)$")
PART_KEYS = {"before", "note", "caption", "after", "fix", "title"}


def parse_hook(raw):
    pieces = re.split(r"\*([^*]+)\*", raw)
    words = []
    for i, piece in enumerate(pieces):
        marked = (i % 2 == 1)
        for w in piece.split():
            words.append((w.upper(), marked))
    if not any(m for _, m in words) and len(words) >= 3:
        words = [(w, i >= len(words) - 2) for i, (w, _) in enumerate(words)]
    return [(w, RED if m else CREAM) for w, m in words]


def gold_last(text, upper=False):
    ws = text.upper().split() if upper else text.split()
    pairs = [(w, CREAM) for w in ws]
    if pairs:
        pairs[-1] = (pairs[-1][0], GOLD)
    return pairs


def parse(lines):
    spec = dict(hook=None, views="", mistakes=[], checklist=[], brand=None)
    cur = None
    section = None
    for raw in lines:
        for line in raw.split("\n"):
            line = re.sub(r"^\s*[-•]\s+", "", line.strip())
            if not line or line.lower() == "_no response_":
                continue
            m = LINE_RE.match(line)
            if not m:
                if section == "checklist":
                    spec["checklist"].append(line)
                continue
            key = m.group(1).strip().lower()
            val = m.group(3).strip()
            if key == "mistake":
                parts = [p.strip() for p in val.split("|") if p.strip()]
                cur = dict(title="", before="", note="", after="", fix="")
                spec["mistakes"].append(cur)
                for i, part in enumerate(parts):
                    pm = re.match(r"^([A-Za-z]+)\s*:\s*(.*)$", part)
                    if pm and pm.group(1).lower() in PART_KEYS:
                        k = pm.group(1).lower()
                        cur["title" if k == "title" else ("note" if k == "caption" else k)] = pm.group(2).strip()
                    elif i == 0:
                        cur["title"] = part
                section = None
            elif key in ("before", "note", "caption", "after", "fix", "title"):
                if cur is not None:
                    k = "note" if key == "caption" else key
                    cur[k] = val
                section = None
            elif key == "hook":
                spec["hook"] = val
                section = None
            elif key == "views":
                spec["views"] = val
                section = None
            elif key == "checklist":
                section = "checklist"
                for part in [p for p in val.split("|") if p.strip()]:
                    spec["checklist"].append(part.strip())
            elif key == "brand":
                spec["brand"] = [p.strip() for p in val.split("|")]
                section = None
            else:
                section = None
    spec["mistakes"] = [m for m in spec["mistakes"] if m["title"] or m["before"] or m["after"]][:MAX_MISTAKES]
    items = []
    for part in spec["checklist"]:
        pm = re.split(r"\s+[-–—]\s+", part, maxsplit=1)
        items.append((pm[0].strip(), pm[1].strip() if len(pm) > 1 else ""))
    spec["checklist"] = items[:MAX_CHECK]
    if spec["brand"] is not None:
        b = spec["brand"] + ["", "", "", ""]
        spec["brand"] = dict(name=b[0], tagline=b[1], button=b[2], small=b[3])
        if not spec["brand"]["name"] and not spec["brand"]["tagline"]:
            spec["brand"] = None
    return spec


# ---------- sections ----------

class Section(object):
    name = "section"
    dur = 1.0
    start = 0.0


class Hook(Section):
    name = "hook"
    dur = 4.0

    def __init__(self, hook, views):
        self.base = glow_base(540, 760, 1000, 1000, 0.45, (120, 84, 28))
        bok = bokeh_layer((W, H), 11, 42, (0, 0, W, 1300), 9)
        self.base.paste(bok, (0, 0), bok)
        # dark silhouette with a gold rim light
        rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(rim)
        for box in [(365, 1050, 715, 1480), (110, 1480, 970, 2300)]:
            dr.ellipse((box[0] - 6, box[1] - 8, box[2] - 6, box[3] - 8), fill=GOLD + (170,))
        rim = rim.filter(ImageFilter.GaussianBlur(7))
        self.base.paste(rim, (0, 0), rim)
        sil = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ds = ImageDraw.Draw(sil)
        for box in [(365, 1050, 715, 1480), (110, 1480, 970, 2300)]:
            ds.ellipse(box, fill=(7, 5, 3, 255))
        self.base.paste(sil, (0, 0), sil)
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dsh = ImageDraw.Draw(shade)
        for y in range(1100, H):
            dsh.line([(0, y), (W, y)], fill=(0, 0, 0, int(150 * (y - 1100) / float(H - 1100))))
        self.base.paste(shade, (0, 0), shade)
        self.pill = pill(320, 72, (25, 20, 14), views, CREAM, size=34, ls=1, outline=GOLD) if views else None
        size, lines = fit(hook, "title", 210, 80, 900, 540)
        self.text = stagger(layout_block(lines, "title", size, 540, 760), 0.3, 0.14)

    def frame(self, t):
        im = self.base.copy()
        if self.pill is not None:
            e = ease_out(prog(t, 0.2, 0.5))
            put(im, self.pill, 540, 300, alpha=e, dy=(1 - e) * -30)
        for it in self.text:
            anim(im, it, t, it["t0"], dur=0.55, rise=60)
        return im


class Mistake(Section):
    name = "mistake"
    dur = 6.5

    def __init__(self, num, m):
        self.num = num
        self.base = glow_base(540, 700, 900, 900, 0.30, (120, 86, 28))
        self.label = layout_block([[("MISTAKE %02d" % num, GOLD)]], "body", 30, 540, 240, ls=8)
        tsize, tlines = fit([(w.upper(), CREAM) for w in m["title"].split()], "title", 150, 60, 960, 150)
        self.title = stagger(layout_block(tlines, "title", tsize, 540, 350), 0.15, 0.07)
        self.before_bg = self._before_bg(num)
        self.after_bg = self._after_bg(num)
        self.card_mask = rounded_mask(CARD_W, CARD_H, 38)
        bt = '"' + m["before"] + '"' if m["before"] else ""
        bsize, blines = fit([(w, CREAM) for w in bt.split()], "body", 62, 34, 640, 260)
        self.before = stagger(layout_block(blines, "body", bsize, 390, 380), 1.7, 0.1)
        asize, alines = fit(gold_last(m["after"], upper=True), "title", 124, 60, 640, 200)
        self.after = stagger(layout_block(alines, "title", asize, 390, 380), 3.5, 0.09)
        for it in self.after:
            it["scale_from"] = 1.5
        self.note = layout_block(fit(gold_last(m["note"]), "body", 44, 30, 960, 110)[1], "body", 44, 540, 1420) \
            if m["note"] else []
        self.fix = []
        if m["fix"]:
            fix_text = m["fix"] if m["fix"].lower().startswith("fix") else "Fix: " + m["fix"]
            fpairs = gold_last(fix_text)
            if fpairs and fpairs[0][0].lower().startswith("fix"):
                fpairs[0] = (fpairs[0][0], GOLD)
            fsize, flines = fit(fpairs, "body", 44, 30, 960, 110)
            self.fix = layout_block(flines, "body", fsize, 540, 1420)
        self.tag_before = pill(170, 56, RED, "BEFORE", CREAM, size=28, ls=3)
        self.tag_after = pill(170, 56, YELLOW, "AFTER", INK, size=28, ls=3)
        panel = self._panel_label()
        self.panel_label = panel

    @staticmethod
    def _panel_label():
        return layout_block([[("VIEWERS", MUTED), ("STILL", MUTED), ("WATCHING", MUTED)]],
                            "body", 22, 0, 652, ls=4, align="l", x_left=60)

    @staticmethod
    def _before_bg(seed):
        rnd = random.Random(900 + seed)
        im = vgrad(CARD_W, CARD_H, (46, 42, 42), (16, 15, 18))
        d = ImageDraw.Draw(im, "RGBA")
        x = -10
        while x < CARD_W:
            bw = rnd.randint(50, 110)
            bh = rnd.randint(170, 460)
            d.rectangle((x, CARD_H - bh, x + bw, CARD_H), fill=(26, 26, 32, 255))
            for wy in range(CARD_H - bh + 24, CARD_H - 30, 34):
                for wx in range(int(x) + 10, int(x + bw) - 12, 22):
                    if rnd.random() < 0.3:
                        d.rectangle((wx, wy, wx + 6, wy + 9), fill=(255, 210, 120, 170))
            x += bw + rnd.randint(4, 20)
        im = im.filter(ImageFilter.GaussianBlur(3)).convert("RGBA")
        im.alpha_composite(Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 120)))
        return im.convert("RGB")

    @staticmethod
    def _after_bg(seed):
        base = vgrad(CARD_W, CARD_H, (34, 26, 34), (8, 8, 12)).convert("RGBA")
        bok = bokeh_layer((CARD_W, CARD_H), 300 + seed, 50, (0, 0, CARD_W, CARD_H), 6, rmin=16, rmax=64)
        base.alpha_composite(bok)
        base.alpha_composite(Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 110)))
        return base.convert("RGB")

    def _card_bg(self, p):
        if p <= 0:
            return self.before_bg.copy()
        if p >= 1:
            return self.after_bg.copy()
        x = int(p * CARD_W)
        out = self.before_bg.copy()
        out.paste(self.after_bg.crop((0, 0, x, CARD_H)), (0, 0))
        ImageDraw.Draw(out).line([(x, 0), (x, CARD_H)], fill=(255, 226, 150), width=5)
        return out

    def frame(self, t):
        im = self.base.copy()
        for it in self.label:
            anim(im, it, t, 0.0, dur=0.5, rise=20)
        for it in self.title:
            anim(im, it, t, it["t0"], dur=0.5, rise=50)
        e = ease_out(prog(t, 0.3, 0.6))
        wipe = ease_io(prog(t, 3.0, 0.6))
        card = self._card_bg(wipe)
        d = ImageDraw.Draw(card)
        # tags: BEFORE (red) swaps to AFTER (yellow)
        swap = ease_io(prog(t, 3.0, 0.4))
        put(card, self.tag_before, 121, 64, alpha=1 - swap)
        put(card, self.tag_after, 121, 64, alpha=swap)
        # loading spinner, then the BEFORE text appears
        sp_alpha = ease_io(prog(t, 0.9, 0.3)) * (1 - ease_io(prog(t, 1.5, 0.25))) * (1 - swap)
        if sp_alpha > 0.01:
            spinner(card, 390, 380, (t * 540) % 360, sp_alpha)
        b_mul = 1 - ease_io(prog(t, 3.0, 0.3))
        for it in self.before:
            anim(card, it, t, it["t0"], dur=0.45, rise=20, mul=b_mul)
        # retention panel with a line that goes flat -> rises
        d.rounded_rectangle((30, 620, 750, 800), radius=24, fill=(0, 0, 0))
        for it in self.panel_label:
            anim(card, it, t, 0.9, dur=0.4, rise=0)
        before_p = ease_out(prog(t, 1.0, 1.4)) * (1 - ease_io(prog(t, 3.0, 0.4)))
        partial_line(d, [(60, 705), (250, 722), (450, 735), (720, 752)], before_p, (150, 150, 150), 5)
        after_p = ease_out(prog(t, 3.6, 1.0))
        partial_line(d, [(60, 760), (260, 735), (460, 705), (720, 690)], after_p, GOLD, 6)
        for it in self.after:
            anim(card, it, t, it["t0"], dur=0.5, rise=0, scale_from=it.get("scale_from", 1.0))
        d.rounded_rectangle((0, 0, CARD_W - 1, CARD_H - 1), radius=38, outline=GOLD_DIM, width=2)
        # caption under the card: note while BEFORE, fix once AFTER
        out = self.base_frame_card(im, card, e)
        note_a = ease_out(prog(t, 1.0, 0.4)) * (1 - ease_io(prog(t, 3.0, 0.3)))
        for it in self.note:
            put(out, it["sp"], it["cx"], it["cy"], alpha=note_a)
        fix_a = ease_out(prog(t, 4.0, 0.5))
        for it in self.fix:
            put(out, it["sp"], it["cx"], it["cy"], alpha=fix_a)
        return out

    def base_frame_card(self, im, card, e):
        mask = self.card_mask if e >= 0.996 else self.card_mask.point(lambda v: int(v * e))
        im.paste(card, (CARD_X, int(round(CARD_Y + (1 - e) * 70))), mask)
        return im


class Checklist(Section):
    name = "checklist"
    dur = 5.0

    def __init__(self, items):
        self.items = items
        self.base = glow_base(540, 900, 900, 900, 0.22, (100, 70, 22))
        self.label = layout_block([[("THE FIX", GOLD)]], "body", 30, 540, 330, ls=8)
        tsize, tlines = fit([(w, CREAM) for w in "BEFORE YOU POST".split()], "title", 130, 60, 960, 150)
        self.title = layout_block(tlines, "title", tsize, 540, 420)
        self.rows = []
        row_bg = Image.new("RGBA", (900, 170), (0, 0, 0, 0))
        d = ImageDraw.Draw(row_bg)
        d.rounded_rectangle((0, 0, 899, 169), radius=28, fill=(26, 21, 14, 235), outline=GOLD_DIM, width=2)
        d.ellipse((58, 43, 58 + 84, 43 + 84), fill=GOLD + (255,))
        for i, (head, sub) in enumerate(items):
            top = 560 + i * 200
            t0 = 0.8 + i * 0.7
            hs, hl = fit([(w, CREAM) for w in head.split()], "body", 46, 30, 600, 60)
            head_items = layout_block(hl, "body", hs, 0, top + 62, align="l", x_left=270)
            sub_items = []
            if sub:
                ss, sl = fit([(w, MUTED) for w in sub.split()], "body", 30, 22, 600, 50)
                sub_items = layout_block(sl, "body", ss, 0, top + 118, align="l", x_left=270)
            self.rows.append(dict(top=top, t0=t0, bg=row_bg, items=stagger(head_items + sub_items, t0 + 0.15, 0.05)))

    def frame(self, t):
        im = self.base.copy()
        for it in self.label:
            anim(im, it, t, 0.0, dur=0.5, rise=20)
        for it in self.title:
            anim(im, it, t, 0.25, dur=0.5, rise=40)
        for row in self.rows:
            p = prog(t, row["t0"], 0.45)
            e = ease_out(p)
            if e <= 0.004:
                continue
            dy = (1 - e) * 40
            rowc = row["bg"].copy()
            q = prog(t, row["t0"] + 0.3, 0.45)
            if q > 0:
                # gold tick drawn in the circle (circle centre is (100, 85) inside the row)
                pts = [(78, 87), (94, 103), (122, 67)]
                ImageDraw.Draw(rowc).line(_partial_pts(pts, q), fill=INK + (255,), width=9, joint="curve")
            put(im, rowc, 540, row["top"] + 85 + dy, alpha=e)
            for it in row["items"]:
                anim(im, it, t, it["t0"], dur=0.45, rise=0)
        return im


def _partial_pts(pts, p):
    """Points of a polyline cut to fraction p of its length (for a tick that draws itself)."""
    lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(lens) * clamp(p)
    out, acc = [pts[0]], 0.0
    for i, L in enumerate(lens):
        if acc + L <= total:
            out.append(pts[i + 1])
            acc += L
        else:
            f = (total - acc) / L if L > 0 else 0.0
            out.append((lerp(pts[i][0], pts[i + 1][0], f), lerp(pts[i][1], pts[i + 1][1], f)))
            break
    return out


class Brand(Section):
    name = "brand"
    dur = 4.0

    def __init__(self, b):
        self.b = b
        base = glow_base(540, 640, 900, 900, 0.5, (150, 110, 40)).convert("RGBA")
        stars = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ds = ImageDraw.Draw(stars)
        rnd = random.Random(77)
        for _ in range(70):
            x, y = rnd.random() * W, rnd.random() * H
            r = rnd.uniform(1.0, 2.6)
            ds.ellipse((x - r, y - r, x + r, y + r), fill=(255, 240, 200, rnd.randint(80, 200)))
        base.alpha_composite(stars)
        self.base = base.convert("RGB")
        initial = (b["name"].strip()[:1] or "N").upper()
        self.N = text_sprite(initial, "serif", 200, GOLD)[0]
        self.ring_r = 140
        self.name_sp = None
        name = b["name"].upper() if b["name"] else ""
        if name:
            nsize, nlines = fit([(w, GOLD) for w in name.split()], "serif", 104, 56, 900, 130, ls=12)
            self.name_items = layout_block(nlines, "serif", nsize, 540, 905, ls=12)
            self.name_sp = self.name_items
        else:
            self.name_items = []
        self.tagline = []
        if b["tagline"]:
            tsize, tlines = fit([(w, MUTED) for w in b["tagline"].split()], "body", 40, 28, 900, 80)
            self.tagline = layout_block(tlines, "body", tsize, 540, 1060)
        self.button = gold_pill(400, 110, b["button"].upper()) if b["button"] else None
        self.small = []
        if b["small"]:
            ssize, slines = fit([(w, MUTED) for w in b["small"].split()], "body", 32, 24, 900, 60)
            self.small = layout_block(slines, "body", ssize, 540, 1410)
        # soft glow behind the button
        if self.button is not None:
            g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(g).rounded_rectangle((540 - 230, 1260 - 80, 540 + 230, 1260 + 80), radius=80,
                                                fill=GOLD + (120,))
            g = g.filter(ImageFilter.GaussianBlur(40))
            self.base.paste(g, (0, 0), g)

    def frame(self, t):
        im = self.base.copy()
        d = ImageDraw.Draw(im)
        # monogram ring: arc spins once, then the ring stays
        sweep = 320 * ease_out(prog(t, 0.0, 1.2))
        layer = Image.new("RGBA", (340, 340), (0, 0, 0, 0))
        dl = ImageDraw.Draw(layer)
        c, R = 170, self.ring_r
        dl.ellipse((c - R, c - R, c + R, c + R), outline=GOLD + (170,), width=3)
        dl.ellipse((c - R + 12, c - R + 12, c + R - 12, c + R - 12), outline=GOLD + (90,), width=1)
        if sweep > 1:
            dl.arc((c - R, c - R, c + R, c + R), start=-90, end=-90 + sweep, fill=GOLD + (255,), width=6)
        put(im, layer, 540, 590, alpha=ease_out(prog(t, 0.0, 0.4)))
        e = ease_back(prog(t, 0.2, 0.7))
        put(im, self.N, 540, 590, scale=lerp(0.8, 1.0, e), alpha=ease_out(prog(t, 0.2, 0.5)))
        # line: name fades in, then a gold shimmer sweeps across it
        if self.name_items:
            it = self.name_items[0]
            ne = ease_out(prog(t, 0.9, 0.6))
            sp = it["sp"]
            if len(self.name_items) > 1:
                sp = self.name_items[0]["sp"]
            # name is laid out word by word; use the whole name as one sprite for the shimmer
            if not hasattr(self, "_name_full"):
                self._name_full = self._name_sprite()
            full = self._name_full
            if prog(t, 1.6, 2.2) < 1.0 or t >= 1.6:
                full = shimmer(full, prog(t, 1.6, 2.4))
            put(im, full, 540, 905, alpha=ne, dy=(1 - ne) * 20)
        w_line = int(0.56 * W * ease_out(prog(t, 1.0, 0.6)))
        if w_line > 2:
            d.line([(540 - w_line / 2, 975), (540 + w_line / 2, 975)], fill=GOLD_DIM, width=2)
        for it in self.tagline:
            anim(im, it, t, 1.5, dur=0.5, rise=20)
        if self.button is not None:
            put(im, self.button, 540, 1260, scale=lerp(0.8, 1.0, ease_back(prog(t, 2.0, 0.5))),
                alpha=ease_out(prog(t, 2.0, 0.4)))
        for it in self.small:
            anim(im, it, t, 2.8, dur=0.5, rise=12)
        return im

    def _name_sprite(self):
        name = self.b["name"].upper()
        nsize, _ = fit([(w, GOLD) for w in name.split()], "serif", 104, 56, 900, 130, ls=12)
        sp, _, _ = text_sprite(name, "serif", nsize, GOLD, ls=12)
        return sp


# ---------- timeline ----------

def build(spec):
    secs = []
    if spec["hook"]:
        secs.append(Hook(parse_hook(spec["hook"]), spec["views"]))
    for i, m in enumerate(spec["mistakes"]):
        secs.append(Mistake(i + 1, m))
    if spec["checklist"]:
        secs.append(Checklist(spec["checklist"]))
    if spec["brand"]:
        secs.append(Brand(spec["brand"]))
    t = 0.0
    for s in secs:
        s.start = t
        t += s.dur - XFADE
    return secs


def frame_at(secs, T, total):
    k = 0
    for i, s in enumerate(secs):
        if T >= s.start:
            k = i
    s = secs[k]
    local = T - s.start
    cur = s.frame(local)
    black = Image.new("RGB", (W, H), (0, 0, 0))
    if local < XFADE:
        a = ease_io(local / XFADE)
        if k > 0:
            p = secs[k - 1]
            cur = Image.blend(p.frame(T - p.start), cur, a)
        else:
            cur = Image.blend(black, cur, a)
    if T > total - 0.5:
        cur = Image.blend(black, cur, ease_io((total - T) / 0.5))
    return cur


def run(lines, out_path, plan_only=False):
    spec = parse(lines)
    secs = build(spec)
    if not secs:
        print("ERROR: explainer style found no hook, mistake, checklist or brand lines")
        return 2
    total = secs[-1].start + secs[-1].dur - XFADE
    print(f"explainer: sections={len(secs)} duration={total:.1f}s size={W}x{H} fps={FPS}")
    for s in secs:
        extra = ""
        if s.name == "mistake":
            extra = f" title={spec['mistakes'][secs.index(s) - (1 if spec['hook'] else 0)]['title']!r}"
        print(f"  {s.name:9s} start={s.start:5.2f}s dur={s.dur:.1f}s{extra}")
    if plan_only:
        return 0
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an",
           "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nframes = int(round(total * FPS))
    for f in range(nframes):
        img = frame_at(secs, f / float(FPS), total).convert("RGB")
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        print("ERROR: ffmpeg failed")
        return 4
    print(f"wrote {out_path} frames={nframes} seconds={nframes / float(FPS):.1f}")
    return 0

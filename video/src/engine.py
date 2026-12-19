"""Drawing kit: palette, type, easing, icons, clay actors (12 fps stop-motion with boil + lip-sync)."""
import json, math, subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
import skia

ROOT = Path(__file__).resolve().parent.parent
KEYED = ROOT / "build" / "keyed"
W, H, FPS = 1920, 1080, 60
CLAY_FPS = 12

# ── palette ────────────────────────────────────────────────────────────────
INK = (13, 16, 22)
INK2 = (23, 28, 37)
PANEL = (28, 34, 45)
LINE = (52, 61, 77)
PAPER = (244, 239, 230)
DIM = (139, 147, 163)
BLUE = (79, 143, 255)      # code layer
MAG = (236, 76, 158)       # dev layer
AMBER = (245, 170, 60)     # prod layer
RED = (255, 92, 80)
OK = (86, 214, 142)
CIPHER = (98, 105, 119)    # ciphertext you hold but can't open
GOLD = (236, 196, 92)


def col(c, a=1.0):
    return skia.Color4f(c[0] / 255, c[1] / 255, c[2] / 255, max(0.0, min(1.0, a)))


def mix(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# ── time ───────────────────────────────────────────────────────────────────
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def in_cubic(x):
    x = clamp(x)
    return x ** 3


def in_out(x):
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def out_back(x, s=1.7):
    x = clamp(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def out_expo(x):
    x = clamp(x)
    return 1 if x >= 1 else 1 - 2 ** (-10 * x)


def pop(t, t0, dur=0.32):
    """0→1 with overshoot, starting at t0."""
    return out_back(prog(t, t0, t0 + dur)) if t >= t0 else 0.0


def lerp(a, b, t):
    return a + (b - a) * t


def hash01(*k):
    h = 2166136261
    for v in k:
        for ch in str(v).encode():
            h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return (h % 100000) / 100000.0


# ── type ───────────────────────────────────────────────────────────────────
INTER = "/usr/share/fonts/inter/Inter.ttc"
WEIGHTS = {400: 0, 500: 10, 600: 12, 700: 14, 800: 16}
MONO = {400: "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Regular.ttf", 500: "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Medium.ttf",
        700: "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Bold.ttf"}


@lru_cache(None)
def typeface(kind, weight):
    if kind == "mono":
        return skia.Typeface.MakeFromFile(MONO.get(weight, MONO[400]))
    return skia.Typeface.MakeFromFile(INTER, WEIGHTS.get(weight, 0))


@lru_cache(None)
def font(kind, weight, size):
    f = skia.Font(typeface(kind, weight), size)
    f.setSubpixel(True)
    f.setEdging(skia.Font.Edging.kSubpixelAntiAlias)
    return f


def text_w(s, size, weight=500, kind="sans"):
    return font(kind, weight, round(size * 4) / 4).measureText(s)


def text(c, s, x, y, size, color=PAPER, alpha=1.0, weight=500, kind="sans", align="center", track=0.0):
    """Draw text with baseline at y. align: left|center|right. Returns width."""
    if alpha <= 0.002 or not s:
        return 0
    f = font(kind, weight, round(size * 4) / 4)
    w = f.measureText(s) + track * (len(s) - 1)
    x0 = x - w / 2 if align == "center" else (x - w if align == "right" else x)
    p = skia.Paint(AntiAlias=True, Color4f=col(color, alpha))
    if track == 0:
        c.drawString(s, x0, y, f, p)
    else:
        xx = x0
        for ch in s:
            c.drawString(ch, xx, y, f, p)
            xx += f.measureText(ch) + track
    return w


def cap_h(size):
    return size * 0.727  # Inter cap height ratio


# ── paints & shapes ────────────────────────────────────────────────────────
def fill(color, alpha=1.0, blur=0.0):
    p = skia.Paint(AntiAlias=True, Color4f=col(color, alpha))
    if blur > 0:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


def stroke(color, width, alpha=1.0, cap=skia.Paint.kRound_Cap):
    p = skia.Paint(AntiAlias=True, Color4f=col(color, alpha), Style=skia.Paint.kStroke_Style, StrokeWidth=width)
    p.setStrokeCap(cap)
    p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


def rrect(c, x, y, w, h, r, color=None, alpha=1.0, line=None, lw=4, lalpha=None, blur=0.0):
    rect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)
    if color is not None:
        c.drawRRect(rect, fill(color, alpha, blur))
    if line is not None:
        c.drawRRect(rect, stroke(line, lw, alpha if lalpha is None else lalpha))


def circle(c, x, y, r, color=None, alpha=1.0, line=None, lw=4, blur=0.0):
    if color is not None:
        c.drawCircle(x, y, r, fill(color, alpha, blur))
    if line is not None:
        c.drawCircle(x, y, r, stroke(line, lw, alpha))


def glow(c, x, y, r, color, alpha=0.5):
    p = skia.Paint(AntiAlias=True)
    p.setShader(skia.GradientShader.MakeRadial(skia.Point(x, y), r, [col(color, alpha), col(color, 0)], None))
    c.drawCircle(x, y, r, p)


def line(c, x0, y0, x1, y1, color, width=4, alpha=1.0, dash=None):
    p = stroke(color, width, alpha)
    if dash:
        p.setPathEffect(skia.DashPathEffect.Make(dash, 0))
    c.drawLine(x0, y0, x1, y1, p)


def bezier_pt(p0, p1, p2, t):
    a = (1 - t) ** 2
    b = 2 * (1 - t) * t
    d = t * t
    return (a * p0[0] + b * p1[0] + d * p2[0], a * p0[1] + b * p1[1] + d * p2[1])


def arc_path(p0, p1, lift):
    mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 - lift)
    return mid


# ── backgrounds ────────────────────────────────────────────────────────────
@lru_cache(None)
def _grain_image(seed=3, size=256):
    rng = np.random.default_rng(seed)
    n = rng.random((size, size)).astype(np.float32)
    v = (n * 255).astype(np.uint8)
    rgba = np.dstack([v, v, v, np.full_like(v, 255)])
    return skia.Image.fromarray(rgba, colorType=skia.kRGBA_8888_ColorType)


def grain_paint(alpha=0.18, shift=0):
    img = _grain_image()
    m = skia.Matrix.Translate(shift % 256, (shift * 37) % 256)
    sh = img.makeShader(skia.TileMode.kRepeat, skia.TileMode.kRepeat, skia.SamplingOptions(), m)
    p = skia.Paint(AntiAlias=True, Shader=sh, Alphaf=alpha)
    p.setBlendMode(skia.BlendMode.kOverlay)
    return p


def digital_bg(c, t, tint=None, tint_a=0.0):
    c.clear(col(INK))
    # soft vignette + faint dot grid that tells you this is the "diagram" world
    p = skia.Paint(AntiAlias=True)
    p.setShader(skia.GradientShader.MakeRadial(skia.Point(W / 2, H * 0.45), W * 0.75, [col(INK2), col(INK)], None))
    c.drawRect(skia.Rect.MakeWH(W, H), p)
    if tint is not None and tint_a > 0:
        glow(c, W / 2, H / 2, W * 0.6, tint, tint_a)
    dots = skia.Paint(AntiAlias=True, Color4f=col(LINE, 0.55))
    pts = [skia.Point(x, y) for x in range(60, W, 60) for y in range(60, H, 60)]
    dots.setStrokeWidth(2.4)
    dots.setStrokeCap(skia.Paint.kRound_Cap)
    c.drawPoints(skia.Canvas.kPoints_PointMode, pts, dots)


@lru_cache(None)
def image(name):
    p = KEYED / f"{name}.png"
    return skia.Image.open(str(p))


def set_bg(c, t, zoom=1.0, cx=W / 2, cy=H / 2):
    """The clay set: locked-off camera, tiny exposure flicker per clay frame (real stop motion)."""
    k = int(t * CLAY_FPS)
    img = image("set_backdrop")
    c.save()
    c.translate(cx, cy)
    c.scale(zoom, zoom)
    c.translate(-W / 2, -H / 2)
    c.drawImageRect(img, skia.Rect.MakeWH(W, H), skia.SamplingOptions(skia.FilterMode.kLinear))
    c.restore()
    flick = (hash01("flick", k) - 0.5) * 0.035
    if flick > 0:
        c.drawRect(skia.Rect.MakeWH(W, H), fill((255, 240, 220), flick))
    else:
        c.drawRect(skia.Rect.MakeWH(W, H), fill((0, 0, 0), -flick))


# ── clay actors ────────────────────────────────────────────────────────────
META = json.loads((KEYED / "meta.json").read_text())
TALKERS = {"host_base", "host_explain", "host_hold", "host_shrug"}
LIPS = None


def _lips():
    global LIPS
    if LIPS is None:
        p = ROOT / "build" / "lipsync.npy"
        LIPS = np.load(p) if p.exists() else np.zeros(1)
    return LIPS


def mouth_level(t):
    lv = _lips()
    k = int(t * CLAY_FPS)
    return float(lv[k]) if 0 <= k < len(lv) else 0.0


def clay(c, group, pose, x, feet_y, height, t, talk=False, flip=False, alpha=1.0, shadow="digital", seed=0, rot=0.0, blink=True,
         scale_y=1.0):
    """Draw a clay figure. Poses hold on 12 fps 'twos'; each clay frame gets its own tiny boil."""
    if alpha <= 0.003 or height <= 1:
        return
    k = int(t * CLAY_FPS)
    tc = k / CLAY_FPS
    name = pose
    if talk and pose in TALKERS:
        lv = mouth_level(tc)
        if lv > 0.68:
            name = pose + "_open"
        elif lv > 0.25:
            name = pose + "_mid"
    elif group == "host" and pose == "host_base" and blink and (k % 47) in (0,):
        name = "host_blink"
    m = META[group]
    img = image(name)
    fig_h = m["feet"] - m["top"]
    s = height / fig_h
    jx = (hash01(group, seed, k, "x") - 0.5) * 2.2
    jy = (hash01(group, seed, k, "y") - 0.5) * 1.6
    jr = (hash01(group, seed, k, "r") - 0.5) * 0.7 + rot
    js = 1 + (hash01(group, seed, k, "s") - 0.5) * 0.008
    if shadow:
        sw = m["w"] * s * 0.36
        sa = 0.42 if shadow == "set" else 0.5
        scol = (30, 22, 14) if shadow == "set" else (0, 0, 0)
        c.drawOval(skia.Rect.MakeXYWH(x - sw, feet_y - sw * 0.13, sw * 2, sw * 0.26), fill(scol, sa * alpha, blur=10))
    c.save()
    c.translate(x + jx, feet_y + jy)
    c.rotate(jr)
    c.scale(s * js * (-1 if flip else 1), s * js * scale_y)
    # image coordinates: feet at (w/2, feet)
    dst = skia.Rect.MakeXYWH(-m["w"] / 2, -m["feet"], m["w"], m["h"])
    p = skia.Paint(AntiAlias=True, Alphaf=alpha)
    c.drawImageRect(img, dst, skia.SamplingOptions(skia.CubicResampler.Mitchell()), p)
    c.restore()


def avatar(c, group, x, y, r, t, ring=None, alpha=1.0, gray=False, seed=0):
    """Circular clay head token (12 fps boil)."""
    if alpha <= 0.003 or r < 1:
        return
    k = int(t * CLAY_FPS)
    img = image(f"avatar_{group}")
    jx = (hash01("av", group, seed, k) - 0.5) * 1.2
    c.save()
    path = skia.Path()
    path.addCircle(x, y, r)
    circle(c, x, y + r * 0.08, r * 1.02, (0, 0, 0), 0.35 * alpha, blur=8)
    c.clipPath(path, skia.ClipOp.kIntersect, True)
    circle(c, x, y, r, PANEL, alpha)
    p = skia.Paint(AntiAlias=True, Alphaf=alpha)
    if gray:
        p.setColorFilter(skia.ColorFilters.Matrix([0.3, 0.59, 0.11, 0, 0] * 3 + [0, 0, 0, 1, 0]))
    c.drawImageRect(img, skia.Rect.MakeXYWH(x - r + jx, y - r, 2 * r, 2 * r), skia.SamplingOptions(skia.CubicResampler.Mitchell()), p)
    c.restore()
    if ring:
        circle(c, x, y, r + 3, None, alpha, line=ring, lw=5)


# ── icons (drawn, flat, 6px strokes) ───────────────────────────────────────
def icon_db(c, x, y, s, color=BLUE, a=1.0):
    w, h = s, s * 1.05
    for i, yy in enumerate([y - h * 0.35, y, y + h * 0.35]):
        c.drawOval(skia.Rect.MakeXYWH(x - w / 2, yy - h * 0.14, w, h * 0.28), fill(color, a * (0.95 - 0.12 * i)))
    for yy in [y - h * 0.35, y, y + h * 0.35]:
        c.drawOval(skia.Rect.MakeXYWH(x - w / 2, yy - h * 0.14, w, h * 0.28), stroke(INK, 4, a * 0.9))


def icon_card(c, x, y, s, color=AMBER, a=1.0):
    rrect(c, x - s * 0.6, y - s * 0.38, s * 1.2, s * 0.76, s * 0.1, color, a)
    c.drawRect(skia.Rect.MakeXYWH(x - s * 0.6, y - s * 0.2, s * 1.2, s * 0.14), fill(INK, a * 0.8))
    rrect(c, x - s * 0.45, y + s * 0.06, s * 0.3, s * 0.16, 4, PAPER, a * 0.85)


def icon_receipt(c, x, y, s, color=PAPER, a=1.0):
    pth = skia.Path()
    w, h = s * 0.8, s * 1.0
    pth.moveTo(x - w / 2, y - h / 2)
    pth.lineTo(x + w / 2, y - h / 2)
    n = 5
    pth.lineTo(x + w / 2, y + h / 2)
    for i in range(n):
        xx = x + w / 2 - (i + 0.5) * w / n
        pth.lineTo(xx, y + h / 2 - s * 0.08)
        pth.lineTo(x + w / 2 - (i + 1) * w / n, y + h / 2)
    pth.close()
    c.drawPath(pth, fill(color, a))
    text(c, "$", x, y + s * 0.18, s * 0.55, INK, a, 800)


def icon_lock(c, x, y, s, color=PAPER, a=1.0, open_=0.0, body=None):
    sw = max(3, s * 0.11)
    c.save()
    c.translate(0, -open_ * s * 0.22)
    pth = skia.Path()
    pth.addArc(skia.Rect.MakeXYWH(x - s * 0.28, y - s * 0.62, s * 0.56, s * 0.6), 180, 180)
    c.drawPath(pth, stroke(color, sw, a))
    c.drawLine(x - s * 0.28, y - s * 0.32, x - s * 0.28, y - s * 0.05, stroke(color, sw, a))
    c.drawLine(x + s * 0.28, y - s * 0.32, x + s * 0.28, y - s * (0.05 + open_ * 0.0), stroke(color, sw, a))
    c.restore()
    rrect(c, x - s * 0.42, y - s * 0.1, s * 0.84, s * 0.62, s * 0.12, body or color, a)
    circle(c, x, y + s * 0.18, s * 0.07, INK, a * 0.8)


def icon_bubble(c, x, y, s, color=PAPER, a=1.0):
    rrect(c, x - s * 0.55, y - s * 0.4, s * 1.1, s * 0.7, s * 0.2, None, a, line=color, lw=s * 0.08)
    pth = skia.Path()
    pth.moveTo(x - s * 0.25, y + s * 0.28)
    pth.lineTo(x - s * 0.38, y + s * 0.5)
    pth.lineTo(x - s * 0.05, y + s * 0.3)
    c.drawPath(pth, stroke(color, s * 0.08, a))
    for i in range(3):
        circle(c, x - s * 0.22 + i * s * 0.22, y - s * 0.05, s * 0.06, color, a)


def icon_vault(c, x, y, s, color=PAPER, a=1.0):
    rrect(c, x - s * 0.55, y - s * 0.5, s * 1.1, s * 1.0, s * 0.12, None, a, line=color, lw=s * 0.08)
    circle(c, x, y, s * 0.26, None, a, line=color, lw=s * 0.07)
    for k in range(4):
        ang = k * math.pi / 2 + 0.4
        c.drawLine(x, y, x + math.cos(ang) * s * 0.26, y + math.sin(ang) * s * 0.26, stroke(color, s * 0.05, a))


def icon_key(c, x, y, s, color=PAPER, a=1.0):
    circle(c, x - s * 0.28, y, s * 0.2, None, a, line=color, lw=s * 0.09)
    c.drawLine(x - s * 0.08, y, x + s * 0.45, y, stroke(color, s * 0.09, a))
    c.drawLine(x + s * 0.3, y, x + s * 0.3, y + s * 0.16, stroke(color, s * 0.09, a))
    c.drawLine(x + s * 0.44, y, x + s * 0.44, y + s * 0.12, stroke(color, s * 0.09, a))


def icon_gear(c, x, y, s, color=PAPER, a=1.0):
    pth = skia.Path()
    n = 8
    for i in range(n * 2):
        ang = i * math.pi / n
        r = s * (0.5 if i % 2 == 0 else 0.38)
        for d in (-0.18, 0.18):
            px, py = x + math.cos(ang + d) * r, y + math.sin(ang + d) * r
            (pth.moveTo if (i == 0 and d < 0) else pth.lineTo)(px, py)
    pth.close()
    c.drawPath(pth, stroke(color, s * 0.07, a))
    circle(c, x, y, s * 0.14, None, a, line=color, lw=s * 0.07)


def icon_server(c, x, y, s, color=PAPER, a=1.0):
    for i in range(3):
        yy = y - s * 0.45 + i * s * 0.32
        rrect(c, x - s * 0.5, yy, s, s * 0.26, s * 0.06, None, a, line=color, lw=s * 0.06)
        circle(c, x - s * 0.32, yy + s * 0.13, s * 0.04, color, a)


def icon_laptop(c, x, y, s, color=PAPER, a=1.0, screen=None):
    rrect(c, x - s * 0.5, y - s * 0.42, s, s * 0.62, s * 0.06, screen, a, line=color, lw=s * 0.06)
    rrect(c, x - s * 0.65, y + s * 0.22, s * 1.3, s * 0.1, s * 0.05, color, a)


def icon_disk(c, x, y, s, color=PAPER, a=1.0):
    rrect(c, x - s * 0.5, y - s * 0.5, s, s, s * 0.1, None, a, line=color, lw=s * 0.07)
    rrect(c, x - s * 0.28, y - s * 0.5, s * 0.56, s * 0.3, 3, None, a, line=color, lw=s * 0.06)
    circle(c, x, y + s * 0.15, s * 0.16, None, a, line=color, lw=s * 0.06)


def icon_check(c, x, y, s, color=OK, a=1.0):
    pth = skia.Path()
    pth.moveTo(x - s * 0.4, y)
    pth.lineTo(x - s * 0.1, y + s * 0.3)
    pth.lineTo(x + s * 0.45, y - s * 0.32)
    c.drawPath(pth, stroke(color, s * 0.16, a))


def icon_cross(c, x, y, s, color=RED, a=1.0, prog_=1.0):
    p = stroke(color, s * 0.16, a)
    t1 = clamp(prog_ * 2)
    t2 = clamp(prog_ * 2 - 1)
    if t1 > 0:
        c.drawLine(x - s * 0.4, y - s * 0.4, x - s * 0.4 + s * 0.8 * t1, y - s * 0.4 + s * 0.8 * t1, p)
    if t2 > 0:
        c.drawLine(x + s * 0.4, y - s * 0.4, x + s * 0.4 - s * 0.8 * t2, y - s * 0.4 + s * 0.8 * t2, p)


def icon_warn(c, x, y, s, color=AMBER, a=1.0):
    pth = skia.Path()
    pth.moveTo(x, y - s * 0.5)
    pth.lineTo(x + s * 0.55, y + s * 0.45)
    pth.lineTo(x - s * 0.55, y + s * 0.45)
    pth.close()
    c.drawPath(pth, fill(color, a))
    text(c, "!", x, y + s * 0.36, s * 0.7, INK, a, 800)


def icon_atom(c, x, y, s, color=PAPER, a=1.0, t=0.0):
    for k in range(3):
        c.save()
        c.translate(x, y)
        c.rotate(k * 60 + t * 40)
        c.drawOval(skia.Rect.MakeXYWH(-s * 0.55, -s * 0.2, s * 1.1, s * 0.4), stroke(color, s * 0.05, a))
        c.restore()
    circle(c, x, y, s * 0.1, color, a)


def icon_rec(c, x, y, s, a=1.0, t=0.0):
    rrect(c, x - s * 0.6, y - s * 0.4, s * 1.2, s * 0.8, s * 0.12, None, a, line=PAPER, lw=s * 0.07)
    circle(c, x - s * 0.22, y, s * 0.16, None, a, line=PAPER, lw=s * 0.06)
    circle(c, x + s * 0.22, y, s * 0.16, None, a, line=PAPER, lw=s * 0.06)
    if int(t * 2) % 2 == 0:
        circle(c, x + s * 0.48, y - s * 0.52, s * 0.1, RED, a)


# ── sealed boxes: the film's one visual rule ───────────────────────────────
def sealed_box(c, x, y, s, color, readable=1.0, a=1.0, t=0.0, label=None, rot=0.0):
    """A layer object. readable=1 → full layer color; 0 → frosted gray ciphertext with a lock."""
    if a <= 0.003:
        return
    c.save()
    c.translate(x, y)
    c.rotate(rot)
    body = mix(CIPHER, color, readable)
    rrect(c, -s / 2, -s / 2 + s * 0.06, s, s, s * 0.18, (0, 0, 0), 0.35 * a, blur=6)
    rrect(c, -s / 2, -s / 2, s, s, s * 0.18, body, a)
    if readable < 0.999:
        # frosted ciphertext grain fades away as it becomes readable
        rect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-s / 2, -s / 2, s, s), s * 0.18, s * 0.18)
        c.save()
        c.clipRRect(rect, True)
        gp = grain_paint(0.55 * (1 - readable) * a, shift=int(t * 30) * 7)
        c.drawRect(skia.Rect.MakeXYWH(-s / 2, -s / 2, s, s), gp)
        c.restore()
        icon_lock(c, 0, s * 0.02, s * 0.42, PAPER, a * (1 - readable) * 0.9, body=None)
    if readable > 0.001:
        # readable: a few "lines of content"
        for i in range(3):
            ww = s * (0.56 - 0.14 * (i == 2))
            rrect(c, -s * 0.3, -s * 0.22 + i * s * 0.17, ww, s * 0.07, s * 0.035, PAPER, a * readable * 0.85)
    rrect(c, -s / 2, -s / 2, s, s, s * 0.18, None, a, line=mix(body, PAPER, 0.25), lw=max(2, s * 0.03), lalpha=a * 0.6)
    c.restore()
    if label:
        text(c, label, x, y + s * 0.5 + 26, 20, DIM, a, 500)


def token(c, x, y, label, color=MAG, a=1.0, scale=1.0, shell=0.0, t=0.0):
    """A secret as a pill: [key  STRIPE_KEY]. shell>0 draws its own colored protective shell (tint)."""
    if a <= 0.003:
        return
    size = 30 * scale
    tw = text_w(label, size, 600, "mono")
    w = tw + 96 * scale
    h = 66 * scale
    if shell > 0:
        pad = 26 * scale * shell
        glow(c, x, y, (w / 2 + pad) * 1.3, color, 0.35 * shell * a)
        rrect(c, x - w / 2 - pad, y - h / 2 - pad, w + 2 * pad, h + 2 * pad, h / 2 + pad, color, 0.22 * shell * a, line=color, lw=4 * scale, lalpha=0.9 * shell * a)
    rrect(c, x - w / 2, y - h / 2 + 5 * scale, w, h, h / 2, (0, 0, 0), 0.4 * a, blur=8)
    rrect(c, x - w / 2, y - h / 2, w, h, h / 2, color, a)
    icon_key(c, x - w / 2 + 40 * scale, y, 34 * scale, INK, a)
    text(c, label, x + 22 * scale, y + size * 0.36, size, INK, a, 700, "mono")
    return w, h


def caption(c, s, t, t0, t1, y=H - 92, size=40, color=PAPER, weight=500, accent=None):
    """One place to read: a single centered line that slides into focus, leaves quickly."""
    if t < t0 - 0.01 or t > t1 + 0.35:
        return
    a_in = out_cubic(prog(t, t0, t0 + 0.28))
    a_out = 1 - prog(t, t1, t1 + 0.3)
    a = a_in * a_out
    dy = (1 - a_in) * 14
    if accent:
        w = text_w(s, size, weight)
        rrect(c, W / 2 - w / 2 - 26, y - size * 0.95 + dy, w + 52, size * 1.45, 16, INK, 0.72 * a)
    text(c, s, W / 2, y + dy, size, color, a, weight)


def panel(c, x, y, w, h, title=None, a=1.0, accent=LINE):
    rrect(c, x, y + 10, w, h, 22, (0, 0, 0), 0.45 * a, blur=18)
    rrect(c, x, y, w, h, 22, PANEL, a, line=accent, lw=2.5, lalpha=a * 0.9)
    if title:
        for i, cc in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            circle(c, x + 28 + i * 22, y + 26, 6.5, cc, a * 0.8)
        text(c, title, x + w / 2, y + 33, 20, DIM, a, 500, "mono")

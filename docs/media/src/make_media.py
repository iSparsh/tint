"""Builds the README's screenshots and animated GIFs.

Terminal images are rendered from *real* tint output (ANSI captured from `tint demo all` and
`mailbox_session.sh`), not mocked. Diagrams are drawn with Pillow.

    python3 docs/media/src/make_media.py            # writes docs/media/*.png|gif
"""

import math
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parent

MONO = "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Regular.ttf"
MONO_B = "/usr/share/fonts/TTF/JetBrainsMonoNerdFontMono-Bold.ttf"
SANS = "/usr/share/fonts/inter/InterVariable.ttf"
FALLBACK = "/usr/share/fonts/TTF/DejaVuSansMono.ttf"  # arrows and symbols JetBrains Mono lacks

BG = (15, 17, 23)
PANEL = (24, 27, 36)
CHROME = (32, 36, 48)
FG = (220, 223, 230)
DIM = (120, 127, 142)
ANSI = {31: (240, 98, 98), 32: (110, 210, 130), 33: (236, 190, 90), 34: (110, 160, 245), 35: (220, 120, 220), 36: (90, 200, 220)}

# The film's palette: color = you can open it, frosted gray = you hold it but can't.
CODE = (110, 160, 245)
DEV = (240, 176, 64)
PROD = (226, 96, 196)
NEW = (80, 205, 190)
GRAY = (92, 98, 112)
GRAY_FILL = (52, 56, 68)


def font(path, size):
    return ImageFont.truetype(path, size)


# ───────────────────────────── terminal rendering ─────────────────────────────

SGR = re.compile(r"\x1b\[([0-9;]*)m")


def parse(line):
    """ANSI line -> [(text, color, bold)]."""
    spans, fg, bold, dim, pos = [], FG, False, False, 0
    for m in SGR.finditer(line):
        if m.start() > pos:
            spans.append((line[pos : m.start()], DIM if dim and fg == FG else fg, bold))
        for code in [int(c) for c in (m.group(1) or "0").split(";") if c]:
            if code == 0:
                fg, bold, dim = FG, False, False
            elif code == 1:
                bold = True
            elif code == 2:
                dim = True
            elif code in ANSI:
                fg = ANSI[code]
        pos = m.end()
    if pos < len(line):
        spans.append((line[pos:], DIM if dim and fg == FG else fg, bold))
    return spans


def plain(line):
    return SGR.sub("", line)


class Term:
    def __init__(self, cols=104, size=15, title="tint"):
        self.f, self.fb = font(MONO, size), font(MONO_B, size)
        self.fall = font(FALLBACK, size)
        self.cw = self.f.getlength("M")
        self.lh = int(size * 1.5)
        self.cols, self.title = cols, title
        self.pad, self.bar = 18, 34

    def size(self, n):
        return int(self.pad * 2 + self.cw * self.cols), int(self.bar + self.pad * 2 + self.lh * n)

    def frame(self, lines, n_rows=None, cursor=None):
        w, h = self.size(n_rows or len(lines))
        im = Image.new("RGB", (w, h), BG)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, w - 1, h - 1], 12, fill=PANEL)
        d.rounded_rectangle([0, 0, w - 1, self.bar + 12], 12, fill=CHROME)
        d.rectangle([0, self.bar, w - 1, self.bar + 12], fill=PANEL)
        for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
            d.ellipse([16 + i * 20, 12, 28 + i * 20, 24], fill=c)
        tf = font(SANS, 13)
        d.text((w / 2, 18), self.title, fill=DIM, font=tf, anchor="mm")
        y = self.bar + self.pad
        for line in lines:
            x, col = self.pad, 0
            for text, color, bold in parse(line):
                for ch in text:
                    if col >= self.cols - 1:
                        d.text((x, y), "…", fill=DIM, font=self.f)
                        break
                    f = self.fb if bold else self.f
                    if ch in "⇄↻⚠":
                        f = self.fall
                    d.text((x, y), ch, fill=color, font=f)
                    x += self.cw
                    col += 1
            y += self.lh
        if cursor is not None:
            cx, cy = cursor
            d.rectangle([self.pad + cx * self.cw, self.bar + self.pad + cy * self.lh + 2, self.pad + (cx + 1) * self.cw - 1, self.bar + self.pad + (cy + 1) * self.lh - 3], fill=FG)
        return im


def section(lines, start, end):
    """Demo lines between two step headers (exclusive of headers)."""
    i = next(k for k, l in enumerate(lines) if start in plain(l))
    j = next((k for k, l in enumerate(lines) if k > i and end and end in plain(l)), len(lines))
    out = [l for l in lines[i + 1 : j] if plain(l).strip()]
    return out


def is_cmd(l):
    return re.match(r"^\w+\$ ", plain(l)) is not None


def screenshot(name, lines, title):
    t = Term(title=title)
    t.frame(lines).save(OUT / f"{name}.png", optimize=True)
    print("wrote", name + ".png")


def typing_gif(name, lines, title, cps=38):
    """Commands are typed, output lines appear; frames share one palette-friendly look."""
    t = Term(title=title)
    frames, durs = [], []
    shown = []
    for l in lines:
        if is_cmd(l):
            prompt_end = plain(l).index("$ ") + 2
            # Rebuild the line progressively: prompt + first k chars of the command.
            m = re.match(r"^(.*?\$\x1b\[0m |.*?\$ )(.*)$", l)
            head, cmd = (m.group(1), m.group(2)) if m else (l[:prompt_end], l[prompt_end:])
            cmd_plain = plain(cmd)
            for k in range(0, len(cmd_plain) + 1, 3):
                cur = head + "\x1b[1m" + cmd_plain[:k] + "\x1b[0m"
                frames.append(t.frame(shown + [cur], len(lines), cursor=(len(plain(head)) + k, len(shown))))
                durs.append(int(1000 * 3 / cps))
            shown.append(l)
            frames.append(t.frame(shown, len(lines)))
            durs.append(350)
        else:
            shown.append(l)
            frames.append(t.frame(shown, len(lines)))
            durs.append(140)
    durs[-1] = 3500
    save_gif(name, frames, durs)


def save_gif(name, frames, durs, colors=96):
    pal = frames[-1].quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    q[0].save(OUT / f"{name}.gif", save_all=True, append_images=q[1:], duration=durs, loop=0, optimize=True, disposal=1)
    print("wrote", name + ".gif", f"{(OUT / f'{name}.gif').stat().st_size / 1e6:.1f} MB")


# ───────────────────────────── diagram helpers ─────────────────────────────


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


def canvas(w, h):
    im = Image.new("RGB", (w, h), BG)
    return im, ImageDraw.Draw(im)


def label(d, xy, s, size=18, color=FG, anchor="mm", bold=False):
    f = font(SANS, size)
    if bold:
        f.set_variation_by_axes([700])
    d.text(xy, s, fill=color, font=f, anchor=anchor)


def mono(d, xy, s, size=15, color=FG, anchor="mm"):
    d.text(xy, s, fill=color, font=font(MONO, size), anchor=anchor)


def box(d, cx, cy, w, h, color, opened=True, text=None, size=16, r=10):
    """A sealed layer: solid color when you can open it, frosted gray when you can't."""
    if opened:
        d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], r, fill=mix(BG, color, 0.28), outline=color, width=3)
        tc = color
    else:
        x0, y0, x1, y1 = int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)
        tile = Image.new("RGB", (x1 - x0, y1 - y0), GRAY_FILL)
        td = ImageDraw.Draw(tile)
        for k in range(-(y1 - y0), x1 - x0, 12):  # frosted hatch, clipped to the box
            td.line([k, y1 - y0, k + (y1 - y0), 0], fill=(64, 68, 82), width=2)
        mask = Image.new("L", tile.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, tile.size[0] - 1, tile.size[1] - 1], r, fill=255)
        d._image.paste(tile, (x0, y0), mask)
        d.rounded_rectangle([x0, y0, x1, y1], r, outline=GRAY, width=3)
        tc = (160, 166, 180)
    if text:
        label(d, (cx, cy), text, size, tc, bold=True)


def lock(d, cx, cy, color, s=1.0):
    d.rounded_rectangle([cx - 9 * s, cy - 2 * s, cx + 9 * s, cy + 12 * s], 3, fill=color)
    d.arc([cx - 6 * s, cy - 12 * s, cx + 6 * s, cy + 2 * s], 180, 360, fill=color, width=max(2, int(3 * s)))


def node_laptop(d, cx, cy, name, online=True, color=FG):
    c = color if online else GRAY
    d.rounded_rectangle([cx - 52, cy - 34, cx + 52, cy + 26], 8, outline=c, width=3, fill=PANEL)
    d.line([cx - 66, cy + 32, cx + 66, cy + 32], fill=c, width=5)
    label(d, (cx, cy + 56), name + ("" if online else " (offline)"), 17, c, bold=True)


def packet(d, x, y, color, opened=True, s=14):
    box(d, x, y, s * 2, s * 1.5, color, opened, r=4)


# ───────────────────────────── diagrams ─────────────────────────────


def gif_layers():
    W, H = 960, 440
    files = [("src/app.ts", CODE, 0), (".env", DEV, 1), ("deploy/prod.env", PROD, 2), ("README.md", CODE, 0)]
    layers = [("code", CODE), ("dev", DEV), ("prod", PROD)]
    viewers = [("alice · dev + prod", {0, 1, 2}), ("bob · dev", {0, 1}), ("ci runner · prod", {0, 2})]
    frames, durs = [], []
    T, fps = 9.0, 15
    for i in range(int(T * fps)):
        t = i / fps
        im, d = canvas(W, H)
        label(d, (W / 2, 30), "tint.policy routes every file into a layer; each layer is sealed to its group", 18, DIM)
        d.rounded_rectangle([370, 90, 590, 350], 12, outline=DIM, width=2)
        mono(d, (480, 112), "tint.policy", 15, DIM)
        for k, rule in enumerate(["**/.env*        -> dev", "deploy/prod.env -> prod", "everything else -> code"]):
            mono(d, (480, 150 + k * 26), rule, 12, FG)
        vi = 0 if t < 4.5 else (1 if t < 6.75 else 2)
        vname, can = viewers[vi]
        for k, (fname, color, li) in enumerate(files):
            p = ease((t - 0.6 - k * 0.45) / 1.3)
            sx, sy = 150, 110 + k * 70
            tx, ty = 790, 120 + li * 100
            x, y = lerp(sx, tx, p), lerp(sy, ty, p)
            if p < 1:
                d.rounded_rectangle([x - 90, y - 18, x + 90, y + 18], 6, fill=PANEL, outline=DIM)
                mono(d, (x, y), fname, 14, FG)
        for li, (lname, color) in enumerate(layers):
            arrived = sum(1 for k, f in enumerate(files) if f[2] == li and t > 0.6 + k * 0.45 + 1.3)
            opened = t < 3.6 or li in can
            box(d, 790, 120 + li * 100, 170, 64, color, opened, f"{lname}  ·  {arrived} file{'s' if arrived != 1 else ''}", 16)
            lock(d, 700, 112 + li * 100, color if opened else GRAY, 0.9)
        if t >= 3.6:
            a = ease((t - 3.6) / 0.4)
            label(d, (W / 2, 400), f"seen from  {vname}", 20, mix(BG, FG, a), bold=True)
            label(d, (W / 2, 425), "color = you can open it  ·  frosted = you hold the ciphertext, not the key", 14, mix(BG, DIM, a))
        frames.append(im)
        durs.append(int(1000 / fps))
    durs[-1] = 1500
    save_gif("layers", frames, durs)


def gif_dag():
    W, H = 980, 470
    # (id, lane y, x, text, author color, parents)
    ops = [
        ("c", 235, 90, "create\nalice", FG, []),
        ("b", 235, 230, "add bob\nadmin", FG, ["c"]),
        ("ca", 150, 400, "add carol\nby alice", DEV, ["b"]),
        ("da", 320, 400, "add dave\nby bob", NEW, ["b"]),
        ("m", 235, 570, "share keys\n(merges)", FG, ["ca", "da"]),
        ("p", 235, 730, "add ci→prod\nproposal 1/2", PROD, ["m"]),
        ("ap", 235, 890, "approve\nbob 2/2", PROD, ["p"]),
    ]
    pos = {o[0]: (o[2], o[1]) for o in ops}
    appear = {"c": 0.3, "b": 0.9, "ca": 1.8, "da": 1.8, "m": 3.6, "p": 5.0, "ap": 6.6}
    order = ["c", "b", "ca", "da", "m", "p", "ap"]
    frames, durs = [], []
    T, fps = 11.0, 15
    for i in range(int(T * fps)):
        t = i / fps
        im, d = canvas(W, H)
        title = "two admins act at once: the op log forks instead of conflicting"
        if t > 3.4:
            title = "every peer folds the same DAG in the same order → same members"
        if t > 4.9:
            title = "prod needs 2 approvals: nothing is wrapped to ci until bob approves"
        label(d, (W / 2, 32), title, 18, FG)
        if 1.8 < t < 3.6:
            a = ease((t - 1.8) / 0.4)
            label(d, (400, 90), "alice's laptop (offline)", 14, mix(BG, DEV, a))
            label(d, (400, 392), "bob's laptop (offline)", 14, mix(BG, NEW, a))
        for oid, y, x, text, col, parents in ops:
            if t < appear[oid]:
                continue
            a = ease((t - appear[oid]) / 0.4)
            for p in parents:
                px, py = pos[p]
                d.line([px + 52, py, lerp(px + 52, x - 52, a), lerp(py, y, a)], fill=mix(BG, DIM, a), width=3)
            pending = oid == "p" and t < 6.9
            outline = mix(BG, col, a)
            if pending:
                for k in range(0, 360, 24):
                    d.arc([x - 56, y - 34, x + 56, y + 34], k, k + 12, fill=outline, width=3)
            else:
                d.rounded_rectangle([x - 56, y - 34, x + 56, y + 34], 10, outline=outline, width=3, fill=PANEL)
            for k, ln in enumerate(text.split("\n")):
                label(d, (x, y - 9 + k * 19), ln, 14 if k == 0 else 12, mix(BG, FG if k == 0 else DIM, a), bold=k == 0)
        if t > 4.0:
            for n, oid in enumerate(order):
                ta = 4.0 + n * 0.12
                if t > ta and t > appear[oid]:
                    x, y = pos[oid]
                    a = ease((t - ta) / 0.3)
                    d.ellipse([x - 66, y - 50, x - 42, y - 26], fill=mix(BG, (255, 214, 110), a))
                    label(d, (x - 54, y - 38), str(n + 1), 13, BG, bold=True)
            label(d, (W / 2, 430), "order: parents first · then clearance · seniority · op hash", 15, DIM)
        if t > 7.2:
            a = ease((t - 7.2) / 0.5)
            x, y = pos["ap"]
            lock(d, x, y + 70, mix(BG, PROD, a), 1.2)
            label(d, (x, y + 104), "key → ci", 14, mix(BG, PROD, a), bold=True)
        frames.append(im)
        durs.append(int(1000 / fps))
    durs[-1] = 2000
    save_gif("dag", frames, durs)


def gif_mailbox():
    W, H = 980, 430
    A, G, B = (150, 230), (490, 230), (830, 230)
    frames, durs = [], []
    T, fps = 12.0, 15
    for i in range(int(T * fps)):
        t = i / fps
        im, d = canvas(W, H)
        phase = 0 if t < 3.5 else (1 if t < 7.5 else 2)
        title = ["both online: laptops sync directly over iroh (QUIC, dial by key)",
                 "bob is offline: alice's tint sync pushes sealed items to the git remote",
                 "alice is offline: bob pulls them from git, and only opens what's his"][phase]
        label(d, (W / 2, 34), title, 18, FG)
        node_laptop(d, *A, "alice", online=phase < 2)
        node_laptop(d, *B, "bob", online=phase != 1)
        # git remote
        gx, gy = G
        d.rounded_rectangle([gx - 90, gy - 60, gx + 90, gy + 40], 12, outline=DIM, width=2, fill=PANEL)
        label(d, (gx, gy + 64), "git remote", 17, FG, bold=True)
        mono(d, (gx, gy + 88), "refs/tint/data", 13, DIM)
        stored = 0
        if phase == 0:
            for k in range(6):
                p = ((t * 0.55) + k / 6) % 1
                fwd = k % 2 == 0
                x = lerp(A[0] + 70, B[0] - 70, p if fwd else 1 - p)
                y = A[1] - 70 + (0 if fwd else 26)
                packet(d, x, y, [DEV, PROD, CODE][k % 3], opened=True)
            d.line([A[0] + 70, A[1] - 57, B[0] - 70, B[1] - 57], fill=(48, 54, 70), width=2)
            label(d, (W / 2, 120), "iroh", 13, DIM)
        if phase >= 1:
            pt = t - 3.5
            stored = min(6, int(pt / 0.55)) if phase == 1 else 6
            if phase == 1:
                for k in range(6):
                    p = ease((pt - k * 0.55) / 0.6)
                    if 0 < p < 1:
                        packet(d, lerp(A[0] + 60, gx - 40, p), lerp(A[1] - 10, gy - 10, p), [DEV, PROD, CODE][k % 3])
        pulled = 0
        if phase == 2:
            pt = t - 7.5
            pulled = min(6, int(pt / 0.5))
            for k in range(6):
                p = ease((pt - k * 0.5) / 0.6)
                if 0 < p < 1:
                    col = [DEV, PROD, CODE][k % 3]
                    packet(d, lerp(gx + 40, B[0] - 60, p), lerp(gy - 10, B[1] - 10, p), col, opened=col != PROD)
        for k in range(stored):
            col = [DEV, PROD, CODE][k % 3]
            packet(d, gx - 50 + (k % 3) * 50, gy - 32 + (k // 3) * 34, col, opened=False)
        for k in range(pulled):
            col = [DEV, PROD, CODE][k % 3]
            packet(d, B[0] - 40 + (k % 3) * 40, B[1] + 110 + (k // 3) * 30, col, opened=col != PROD, s=11)
        if phase == 2 and pulled:
            label(d, (B[0], B[1] + 178), "prod stays frosted: bob isn't in prod", 13, DIM)
        if phase >= 1:
            label(d, (gx, gy - 82), "the host stores ciphertext only", 13, DIM)
        frames.append(im)
        durs.append(int(1000 / fps))
    durs[-1] = 2000
    save_gif("mailbox", frames, durs)


def gif_rotation():
    W, H = 980, 420
    people = [("alice", 200), ("bob", 490), ("carol", 780)]
    frames, durs = [], []
    T, fps = 10.0, 15
    for i in range(int(T * fps)):
        t = i / fps
        im, d = canvas(W, H)
        title = "group dev, epoch 1: everyone holds the amber key"
        if t > 2.5:
            title = "bob is removed: the next member to write starts epoch 2"
        if t > 6.0:
            title = "new secrets use epoch 2; bob keeps what he saw, so tint lists what to rotate"
        label(d, (W / 2, 32), title, 18, FG)
        for name, x in people:
            gone = name == "bob" and t > 2.5
            yoff = ease((t - 2.5) / 1.2) * 40 if gone else 0
            c = GRAY if gone else FG
            d.ellipse([x - 34, 100 + yoff, x + 34, 168 + yoff], outline=c, width=3, fill=PANEL)
            label(d, (x, 134 + yoff), name, 16, c, bold=True)
            lock(d, x - 22, 196 + yoff, DEV, 1.0)
            label(d, (x + 14, 202 + yoff), "e1", 13, DEV)
            if not gone and t > 3.8:
                a = ease((t - 3.8) / 0.8)
                lock(d, x - 22, 236, mix(BG, NEW, a), 1.0)
                label(d, (x + 14, 242), "e2", 13, mix(BG, NEW, a))
        if 3.8 < t < 5.5:
            a = ease((t - 3.8) / 0.6)
            for name, x in people:
                if name != "bob":
                    d.line([490, 300, lerp(490, x, a), lerp(300, 250, a)], fill=NEW, width=2)
            label(d, (490, 318), "new key, wrapped to alice + carol (ML-KEM-1024 + P-384)", 13, NEW)
        if t > 6.0:
            a = ease((t - 6.0) / 0.5)
            box(d, 330, 330, 210, 50, NEW, True, ".env · epoch 2", 15)
            box(d, 640, 330, 210, 50, NEW, False, "bob's view", 15)
        if t > 7.4:
            a = ease((t - 7.4) / 0.5)
            label(d, (W / 2, 392), "⚠ bob could read: STRIPE_KEY, DATABASE_URL, so rotate them at the provider", 15, mix(BG, (240, 98, 98), a), bold=True)
        frames.append(im)
        durs.append(int(1000 / fps))
    durs[-1] = 2200
    save_gif("rotation", frames, durs)


def main():
    demo = (HERE / "demo_all.ansi").read_text().splitlines()
    mailbox = (HERE / "mailbox.ansi").read_text().splitlines()
    typing_gif("join", section(demo, "1.2 bob clones", "1.3 alice sees") + section(demo, "1.3 alice sees", "1.4 bob syncs")[10:], "pairing a new teammate")
    screenshot("status", section(demo, "1.3 alice sees", "1.4 bob syncs")[:10], "tint status")
    screenshot("leak", section(demo, "1.5 bob pastes", "1.6 alice picks"), "the leak guard")
    typing_gif("agent", section(demo, "2.2 the agent runs", "2.4 …or through"), "an agent runs through its grant")
    q = section(demo, "3.2 adding the CI", "3.3 alice closes")
    screenshot("quorum", q[: next(i for i, l in enumerate(q) if plain(l).startswith("ci$"))], "prod needs two approvals")
    screenshot("offboard", section(demo, "3.5 bob leaves", "3.6 alice rotates"), "offboarding")
    typing_gif("mailbox_session", mailbox, "the git remote as a mailbox")
    for g in sys.argv[1:] or ["layers", "dag", "mailbox", "rotation"]:
        globals()["gif_" + g]()


if __name__ == "__main__":
    main()

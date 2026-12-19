"""The film. Every beat is keyed to a narration word (timeline.wt). Scenes draw at absolute time t.

Visual rule: color = you can open it; frosted gray = you hold it but can't. Clay = people; diagrams = the system.
"""
import json, math
from pathlib import Path

import skia

import timeline as T
from engine import *  # noqa

wt, ls, le = T.wt, T.ls, T.le
MARKS = json.loads((ROOT / "build" / "music_marks.json").read_text())
CHORD = MARKS["chord68"]
END = CHORD + 3.6
EVENTS = []  # (time, kind, gain, pan) for the sound design pass


def ev(t, kind, gain=1.0, pan=0.0):
    EVENTS.append((round(t, 4), kind, gain, pan))


def q(t):
    """Clay time: positions of clay things only update on 12 fps frames."""
    return math.floor(t * CLAY_FPS) / CLAY_FPS


def shake(t, t0, amp=14, dur=0.28):
    if t < t0 or t > t0 + dur:
        return 0.0, 0.0
    k = (t - t0) / dur
    a = amp * (1 - k) ** 2
    return a * math.sin(t * 90), a * math.cos(t * 77) * 0.6


def typed(s, t, t0, cps=28):
    n = int(max(0, (t - t0)) * cps)
    return s[: min(n, len(s))]


def host_on_set(c, t, pose, x=960, feet=1010, height=820, talk=True, zoom=1.0, zx=None, zy=None):
    c.save()
    zx = x if zx is None else zx
    zy = 420 if zy is None else zy
    c.translate(zx, zy)
    c.scale(zoom, zoom)
    c.translate(-zx, -zy)
    set_bg(c, t)
    clay(c, "host", pose, x, feet, height, t, talk=talk, shadow="set")
    c.restore()


def host_card_rect(x, feet, height):
    m = META["host"]
    s = height / (m["feet"] - m["top"])
    x0, y0, x1, y1 = 272, 443, 480, 594
    return (x + (x0 - m["w"] / 2) * s, feet + (y0 - m["feet"]) * s, (x1 - x0) * s, (y1 - y0) * s)


# ═════════════════════════════════════════════════════════════════ S0 open
ENV_LINES = [("DATABASE_URL", "postgres://app:••••@db/app", BLUE), ("STRIPE_KEY", "sk_live_51Hx••••••", AMBER),
             ("OPENAI_API_KEY", "sk-proj-••••••••", MAG)]
t_env_panel = wt("l01", "dot-env")
t_icons = [wt("l02", "database"), wt("l02", "payments"), wt("l02", "AI")]
t_stamp = wt("l03", "ever")
t_l04 = ls("l04")
t_git = wt("l04", "Git")
ev(0.18, "type", 0.5, -0.3)
ev(t_env_panel, "whoosh", 0.7, 0.4)
for i, ti in enumerate(t_icons):
    ev(ti, "pop", 0.8, 0.5)
ev(wt("l03", "never") - 0.05, "swish", 0.5)
ev(t_stamp - 0.02, "stamp", 1.0, 0.3)
ev(t_l04, "cut", 0.4)
ev(t_git, "pop", 0.6, 0.4)
for k in range(3):
    ev(wt("l04", "whole") + k * 0.12, "tick", 0.4, 0.4)


def sc_open(c, t):
    if t < t_l04:
        hx, feet, hh = 640, 1015, 820
        host_on_set(c, t, "host_hold", x=hx, feet=feet, height=hh, talk=t > 0.8)
        # digital ink on the clay card (mixed media from frame one)
        cx, cy, cw, ch = host_card_rect(hx, feet, hh)
        s = typed(".env", t, 0.15, 10)
        k = int(t * CLAY_FPS)
        jx = (hash01("host", 0, k, "x") - 0.5) * 2.2
        text(c, s, cx + cw / 2 + jx, cy + ch * 0.64, ch * 0.42, (40, 44, 56), 0.92, 700, "mono")
        # projected panel springs out of the card
        p = out_back(prog(t, t_env_panel, t_env_panel + 0.45), 1.2)
        if p > 0:
            px, py, pw, ph = 900, 250, 820, 430
            ax, ay = cx + cw, cy + ch / 2
            x0 = lerp(ax, px, p)
            y0 = lerp(ay, py, p)
            w0 = lerp(cw, pw, p)
            h0 = lerp(ch, ph, p)
            a = clamp(p * 1.5)
            for (ex, ey) in [(px, py), (px, py + ph)]:
                line(c, ax, ay, lerp(ax, ex, p), lerp(ay, ey, p), PAPER, 2, 0.25 * a)
            c.save()
            dx, dy = shake(t, t_stamp, 16)
            c.translate(dx, dy)
            panel(c, x0, y0, w0, h0, ".env" if p > 0.6 else None, a)
            if p > 0.8:
                for i, (k_, v_, cc) in enumerate(ENV_LINES):
                    t0 = t_env_panel + 0.35 + i * 0.32
                    yy = py + 120 + i * 92
                    hl = prog(t, t_icons[i], t_icons[i] + 0.2) * (1 - prog(t, t_icons[i] + 1.0, t_icons[i] + 1.4))
                    if hl > 0:
                        rrect(c, px + 24, yy - 46, pw - 48, 66, 12, cc, 0.16 * hl)
                    s1 = typed(k_ + "=", t, t0, 40)
                    w1 = text(c, s1, px + 44, yy, 30, cc, 1, 700, "mono", "left")
                    s2 = typed(v_, t, t0 + 0.35, 40)
                    text(c, s2, px + 44 + text_w(k_ + "=", 30, 700, "mono"), yy, 30, PAPER, 0.85, 500, "mono", "left")
                    # icon for what that key unlocks
                    ip = pop(t, t_icons[i])
                    if ip > 0:
                        ix, iy = px + pw + 90, yy - 12
                        [icon_db, icon_card, icon_receipt][i](c, ix, iy, 64 * ip, cc if i < 2 else PAPER, clamp(ip))
            # the stamp
            sp = prog(t, t_stamp - 0.12, t_stamp)
            if sp > 0:
                sc = lerp(2.4, 1.0, in_cubic(sp))
                c.save()
                c.translate(px + pw / 2, py + ph / 2 + 30)
                c.rotate(-9)
                c.scale(sc, sc)
                a2 = clamp(sp * 2)
                w = text_w("NEVER COMMIT", 78, 800) + 70
                rrect(c, -w / 2, -66, w, 118, 18, RED, 0.18 * a2, line=RED, lw=9, lalpha=a2)
                text(c, "NEVER COMMIT", 0, 26, 78, RED, a2, 800)
                c.restore()
            c.restore()
    else:
        # "But… why not?" — closer on the host, then the team's shared place appears
        host_on_set(c, t, "host_explain", x=760, feet=1040, height=900, zoom=1.0)
        p = out_cubic(prog(t, t_git, t_git + 0.5))
        if p > 0:
            gx, gy = 1170, 420
            n = 6
            pts = [(gx + i * 110, gy + (i % 2) * 0) for i in range(n)]
            for i in range(n - 1):
                if p * n > i + 1:
                    line(c, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], PAPER, 6, 0.9)
            br = [(gx + 220, gy), (gx + 330, gy - 90), (gx + 440, gy - 90), (gx + 550, gy)]
            if p > 0.5:
                bp = prog(p, 0.5, 1)
                for i in range(3):
                    if bp * 3 > i:
                        line(c, br[i][0], br[i][1], br[i + 1][0], br[i + 1][1], BLUE, 6, 0.9)
                for (x, y) in br[1:3]:
                    circle(c, x, y, 16 * bp, INK, 1, line=BLUE, lw=6)
            for i, (x, y) in enumerate(pts):
                if p * n > i:
                    circle(c, x, y, 18, INK, 1, line=PAPER, lw=6)
            text(c, "git", gx - 70, gy + 12, 40, PAPER, p, 700, "mono", "right")
            for i, g in enumerate(["alice", "bob", "robot"]):
                ap = pop(t, wt("l04", "whole") + i * 0.12)
                avatar(c, g, gx + 120 + i * 170, gy + 190, 58 * ap, t, alpha=clamp(ap), seed=i)
                if ap > 0.5:
                    line(c, gx + 120 + i * 170, gy + 130, gx + 120 + i * 170, gy + 30, LINE, 3, 0.8, dash=[8, 8])
            caption(c, "the one place your team already shares", t, wt("l04", "one"), le("l04") + 0.2, y=H - 90, size=36, accent=True)


# ═════════════════════════════════════════════════════════════════ S1 places
PLACES = [("Slack DM", icon_bubble, wt("l05", "Slack")), ("Password manager", icon_key, wt("l05", "Password")),
          ("Vault", icon_vault, wt("l05", "Vaults")), ("CI settings", icon_gear, wt("l05", "CI"))]
t_safe = wt("l06", "safe")
t_where = wt("l06", "where")
t_wrong = wt("l07", "wrong")
t_exposed = wt("l07", "exposed")
for i, (_, _, ti) in enumerate(PLACES):
    ev(ti - 0.12, "hop", 0.7, -0.6 + i * 0.4)
    ev(ti + 0.12, "land", 0.6, -0.6 + i * 0.4)
ev(t_safe, "thud", 0.5)
ev(t_wrong - 0.1, "hop", 0.8, 0)
ev(t_exposed, "alarm", 0.8, 0)
BOXX = [330, 750, 1170, 1590]


def place_box(c, x, y, w, h, label, icon, a, wall=4.0, wall_col=PAPER, dashed=False, inner=None):
    rrect(c, x - w / 2, y - h / 2 + 10, w, h, 26, (0, 0, 0), 0.4 * a, blur=16)
    rrect(c, x - w / 2, y - h / 2, w, h, 26, inner or PANEL, a)
    p = stroke(wall_col, wall, a)
    if dashed:
        p.setPathEffect(skia.DashPathEffect.Make([18, 14], 0))
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x - w / 2, y - h / 2, w, h), 26, 26), p)
    icon(c, x, y - h * 0.16, 64, DIM, a)
    text(c, label, x, y + h / 2 + 46, 30, PAPER, a, 600)


def sc_places(c, t):
    digital_bg(c, t)
    t0 = ls("l05")
    # token path: starts top center, hops into each box as it appears, then to the git box
    # "the long way round": the key wanders a looping route before it lands anywhere
    route = [(960, 560), (560, 470), (420, 260), (760, 160), (1300, 200), (1520, 380), (1260, 300), (960, 230)]
    rk = in_out(prog(t, t0 - 0.1, PLACES[0][2] - 0.2))
    seg_f = rk * (len(route) - 1)
    si = min(int(seg_f), len(route) - 2)
    u = seg_f - si
    p0, p1 = route[si], route[si + 1]
    tok_pos = (lerp(p0[0], p1[0], u), lerp(p0[1], p1[1], u))
    if rk < 1:
        trail = skia.Path()
        n = 60
        for j in range(n + 1):
            f = rk * (len(route) - 1) * j / n
            k_ = min(int(f), len(route) - 2)
            uu = f - k_
            q0, q1 = route[k_], route[k_ + 1]
            (trail.moveTo if j == 0 else trail.lineTo)(lerp(q0[0], q1[0], uu), lerp(q0[1], q1[1], uu))
        pt = stroke(MAG, 3, 0.45 * (1 - prog(t, PLACES[0][2] - 0.4, PLACES[0][2])))
        pt.setPathEffect(skia.DashPathEffect.Make([6, 12], -t * 40))
        c.drawPath(trail, pt)
    sc = lerp(1.2, 0.9, rk)
    hops = [(ti, (BOXX[i], 540)) for i, (_, _, ti) in enumerate(PLACES)]
    git_y = 830
    lift_up = out_cubic(prog(t, t_wrong - 0.6, t_wrong))
    prev = (960, 230)
    for ti, dst in hops:
        if t >= ti - 0.15:
            k = out_cubic(prog(t, ti - 0.15, ti + 0.18))
            mid = arc_path(prev, dst, 160)
            tok_pos = bezier_pt(prev, mid, dst, k)
            sc = lerp(0.9, 0.62, k) if prev == (960, 230) else 0.62
        prev = dst
    boxes_y = lerp(540, 380, lift_up)
    if t >= t_wrong - 0.6:
        tok_pos = (tok_pos[0], lerp(540, 380, lift_up))
    if t >= t_wrong - 0.1:
        k = in_out(prog(t, t_wrong - 0.1, t_wrong + 0.3))
        start = (BOXX[3], 380)
        dst = (960, git_y)
        tok_pos = bezier_pt(start, arc_path(start, dst, 140), dst, k)
    # boxes
    for i, (label, icon, ti) in enumerate(PLACES):
        a = out_cubic(prog(t, ti - 0.25, ti + 0.05))
        if a <= 0:
            continue
        wall = 4 + 3 * smooth(prog(t, ls("l06"), t_safe)) + 5 * smooth(prog(t, t_safe, t_safe + 0.3)) * (1 - prog(t, t_wrong - 0.6, t_wrong))
        place_box(c, BOXX[i], boxes_y, 330, 240, label, icon, a, wall=wall)
        gl = prog(t, ls("l06") + i * 0.18, ls("l06") + 0.5 + i * 0.18) * (1 - prog(t, t_wrong - 0.8, t_wrong - 0.4))
        if gl > 0:
            glow(c, BOXX[i], boxes_y, 230, PAPER, 0.10 * gl)
    # git box
    ga = out_back(prog(t, t_wrong - 0.5, t_wrong - 0.1))
    if ga > 0:
        exposed = prog(t, t_exposed, t_exposed + 0.25)
        place_box(c, 960, git_y, 360 * ga, 200 * ga, "git repo (cloned everywhere)", lambda c, x, y, s, col_, a: None, clamp(ga),
                  wall=5, wall_col=mix(PAPER, RED, exposed), dashed=True, inner=mix(PANEL, (60, 26, 30), exposed))
        if exposed > 0:
            glow(c, 960, git_y, 420, RED, 0.35 * exposed * (0.6 + 0.4 * math.sin(t * 12)))
            # copies leak to every clone
            for k in range(7):
                ang = -math.pi * (0.1 + 0.8 * k / 6)
                d = 300 + 260 * out_cubic(prog(t, t_exposed + k * 0.04, t_exposed + 0.7 + k * 0.04))
                x = 960 + math.cos(ang) * d * 1.5
                y = git_y + math.sin(ang) * d * 0.55 + 40
                if prog(t, t_exposed + k * 0.04, t_exposed + 0.7) > 0:
                    icon_laptop(c, x, y + 60, 64, DIM, exposed * 0.8)
                    token(c, x, y, "STRIPE_KEY", MAG, exposed, scale=0.38)
    token(c, tok_pos[0], tok_pos[1], "STRIPE_KEY", MAG, 1.0, scale=sc)
    if t > t_exposed:
        text(c, "EXPOSED", 960, git_y - 130, 46, RED, prog(t, t_exposed, t_exposed + 0.2), 800, track=6)
    caption(c, "safety  =  where it is", t, t_where - 0.1, le("l06") + 0.4, y=H - 70, size=40, accent=True)


# ═════════════════════════════════════════════════════════════════ S2 flip
t_what = wt("l08", "What")
t_property = wt("l08", "property")
t_itself = wt("l08", "itself")
t_tint = wt("l09", "tint")
ev(t_what, "cut", 0.4)
ev(t_property, "crumble", 0.8)
ev(t_itself, "shimmer", 0.8)
ev(ls("l09"), "whoosh", 0.4)
ev(t_tint - 0.05, "reveal", 1.0)


def sc_flip(c, t):
    if t < t_what:
        host_on_set(c, t, "host_explain", x=900, feet=1030, height=860)
        return
    digital_bg(c, t, MAG, 0.12 * prog(t, t_itself, t_itself + 0.5))
    if t < ls("l09"):
        # the walls fall away; the secret grows its own protection
        cx, cy = 960, 470
        fall = prog(t, t_property, t_property + 0.9)
        walls = [(-1, 0), (1, 0), (0, -1), (0, 1)]
        for i, (dx, dy) in enumerate(walls):
            f = in_cubic(clamp(fall * 1.3 - i * 0.08))
            a = 1 - f
            if a <= 0:
                continue
            c.save()
            ox = dx * 300
            oy = dy * 150
            c.translate(cx + ox + dx * f * 80, cy + oy + f * 700)
            c.rotate(f * (40 if i % 2 else -35))
            if dx:
                line(c, 0, -150, 0, 150, PAPER, 10, a)
            else:
                line(c, -300, 0, 300, 0, PAPER, 10, a)
            c.restore()
        sh = out_cubic(prog(t, t_itself - 0.2, t_itself + 0.5))
        token(c, cx, cy, "STRIPE_KEY", MAG, 1, scale=1.35, shell=sh, t=t)
        if sh > 0:
            for i, g in enumerate(["alice", "bob"]):
                ang = -math.pi / 2 + (i - 0.5) * 0.9 + 0.15 * math.sin(t * 1.2 + i)
                r = 330
                avatar(c, g, cx + math.cos(ang) * r * 1.2, cy + math.sin(ang) * r * 0.75, 46 * sh, t, ring=MAG, alpha=sh, seed=i)
            text(c, "who may read it travels with it", cx, cy + 210, 30, MAG, sh, 600)
        caption(c, "safety  =  a property of the secret", t, t_property, le("l08") + 0.3, y=H - 80, size=40, accent=True)
    else:
        # the name: letters start as ciphertext gray and become readable, left to right
        tp = t - t_tint
        word = "tint"
        size = 260
        tw = text_w(word, size, 800)
        x = W / 2 - tw / 2
        cols_ = [BLUE, MAG, AMBER, PAPER]
        # before the word lands: the token shrinks toward the dot of the i
        pre = prog(t, ls("l09"), t_tint)
        idot = (x + text_w("t", size, 800) + text_w("i", size, 800) / 2, H / 2 - size * 0.55)
        if tp < 0:
            k = in_out(pre)
            token(c, lerp(960, idot[0], k), lerp(470, idot[1], k), "STRIPE_KEY", MAG, 1 - k * 0.7, scale=lerp(1.35, 0.25, k), shell=1 - k, t=t)
        for i, ch in enumerate(word):
            r = smooth(prog(tp, 0.05 + i * 0.09, 0.3 + i * 0.09))
            a = clamp(prog(tp, -0.05 + i * 0.05, 0.12 + i * 0.05) * 2)
            cc = mix(CIPHER, cols_[i], r)
            text(c, ch, x, H / 2 + size * 0.36, size, cc, a, 800, align="left")
            x += text_w(ch, size, 800)
        text(c, "a little prototype", W / 2, H / 2 + size * 0.36 + 96, 40, DIM, prog(tp, 0.4, 0.8), 500)


# ═════════════════════════════════════════════════════════════════ S3 layers
FILES = [("src/app.ts", "code"), ("src/config.ts", "code"), ("README.md", "code"), (".env", "dev"), ("deploy/prod.env", "prod")]
LAYERS = {"code": (BLUE, 300, "code", "draft → only you, until published"), "dev": (MAG, 530, "dev", ""), "prod": (AMBER, 760, "prod", "")}
RULES = [("**/.env*", "dev", MAG), ("deploy/prod.env", "prod", AMBER), ("everything else", "code", BLUE)]
t_code = wt("l11", "Code")
t_dot = wt("l11", "Dot-env")
t_prod = wt("l11", "Production")
t_lock = wt("l12", "locked")
ev(ls("l10"), "pop", 0.5, -0.6)
ev(wt("l10", "policy"), "pop", 0.6, 0)
ev(wt("l10", "layer"), "pop", 0.6, 0.6)
for tt in (t_code, t_dot, t_prod):
    ev(tt, "zip", 0.8, 0.2)
    ev(tt + 0.55, "land", 0.6, 0.6)
ev(t_lock, "lock", 0.9, 0.6)


def sc_layers(c, t):
    digital_bg(c, t)
    # file list
    a = out_cubic(prog(t, ls("l10") - 0.2, ls("l10") + 0.2))
    fx, fy, fw, fh = 110, 260, 430, 520
    panel(c, fx, fy, fw, fh, "my-project/", a)
    send = {"code": t_code, "dev": t_dot, "prod": t_prod}
    rows = {}
    for i, (name, layer) in enumerate(FILES):
        y = fy + 120 + i * 80
        rows[name] = (fx + 50, y)
        gone = prog(t, send[layer], send[layer] + 0.15)
        text(c, name, fx + 50, y, 30, PAPER, a * (1 - 0.65 * gone), 500, "mono", "left")
    # policy card
    pa = out_back(prog(t, wt("l10", "policy") - 0.1, wt("l10", "policy") + 0.3))
    px, py, pw, ph = 640, 360, 560, 300
    if pa > 0:
        panel(c, px, py, pw, ph, "tint.policy", clamp(pa))
        for i, (pat, lay, cc) in enumerate(RULES):
            yy = py + 120 + i * 62
            on = {"dev": t_dot, "prod": t_prod, "code": t_code}[lay]
            hl = prog(t, on, on + 0.15) * (1 - prog(t, on + 1.0, on + 1.3))
            if hl > 0:
                rrect(c, px + 20, yy - 40, pw - 40, 56, 10, cc, 0.18 * hl)
            text(c, pat, px + 40, yy, 27, PAPER, clamp(pa), 500, "mono", "left")
            text(c, "→ " + lay, px + pw - 40, yy, 27, cc, clamp(pa), 700, "mono", "right")
    # layer slabs
    la = out_cubic(prog(t, wt("l10", "layer") - 0.2, wt("l10", "layer") + 0.25))
    lx, lw, lh = 1300, 500, 170
    for k, (cc, y, name, note) in LAYERS.items():
        if la <= 0:
            break
        yy = y + (1 - la) * 40
        rrect(c, lx, yy - lh / 2 + 10, lw, lh, 24, (0, 0, 0), 0.4 * la, blur=14)
        rrect(c, lx, yy - lh / 2, lw, lh, 24, mix(PANEL, cc, 0.14), la, line=cc, lw=3, lalpha=la)
        rrect(c, lx, yy - lh / 2, 16, lh, 8, cc, la)
        text(c, name, lx + 44, yy - lh / 2 + 46, 34, cc, la, 700, align="left")
        lk = out_back(prog(t, t_lock + (0.1 if k == "dev" else 0.2 if k == "prod" else 0), t_lock + 0.4))
        if lk > 0:
            icon_lock(c, lx + lw - 50, yy - lh / 2 + 44, 40 * lk, cc, clamp(lk))
            members = {"code": ["host"], "dev": ["alice", "bob"], "prod": ["alice", "ci"]}[k]
            for j, g in enumerate(members):
                avatar(c, g, lx + lw - 120 - j * 66, yy - lh / 2 + 44, 26 * lk, t, ring=cc, alpha=clamp(lk), seed=j)
            if note:
                text(c, "only you, until published", lx + 44, yy + 66, 22, DIM, clamp(lk), 500, align="left")
            ex = prog(t, wt("l12", "exactly"), wt("l12", "exactly") + 0.3) * (1 - prog(t, wt("l12", "allowed") + 0.4, wt("l12", "allowed") + 0.8))
            if ex > 0:
                rrect(c, lx - 6, yy - lh / 2 - 6, lw + 12, lh + 12, 28, None, ex, line=cc, lw=4)
    # files flying through the policy into slabs
    slot = {"code": 0, "dev": 0, "prod": 0}
    xoff = {"code": 0.0, "dev": 0.0, "prod": 0.0}
    for name, layer in FILES:
        t0 = send[layer] + 0.07 * slot[layer]
        cc, y, _, _ = LAYERS[layer]
        k = prog(t, t0, t0 + 0.6)
        if k <= 0:
            slot[layer] += 1
            xoff[layer] += text_w(name.split("/")[-1], 22, 600, "mono") + 38
            continue
        sx, sy = rows[name]
        short = name.split("/")[-1]
        w = text_w(short, 22, 600, "mono") + 26
        dst = (lx + 44 + xoff[layer] + w / 2, y + 12)
        xoff[layer] += w + 12
        mid = (px + pw / 2, py + ph / 2)
        if k < 0.5:
            pt = bezier_pt((sx + 120, sy - 10), (500, sy - 120), mid, out_cubic(k * 2))
        else:
            pt = bezier_pt(mid, ((mid[0] + dst[0]) / 2, min(mid[1], dst[1]) - 120), dst, in_out((k - 0.5) * 2))
        short = name.split("/")[-1]
        w = text_w(short, 22, 600, "mono") + 26
        chip_c = cc if k > 0.5 else PAPER
        rrect(c, pt[0] - w / 2, pt[1] - 22, w, 40, 12, mix(PANEL, chip_c, 0.25), 1, line=chip_c, lw=2.5)
        text(c, short, pt[0], pt[1] + 7, 22, PAPER, 1, 600, "mono")
        slot[layer] += 1


# ═════════════════════════════════════════════════════════════════ S4 share (autoshare over iroh)
NODES = {"alice": (430, 590), "bob": (960, 370), "ci": (1490, 590), "robot": (960, 860)}
NODE_POSE = {"alice": "alice2_base", "bob": "bob2_base", "ci": "ci_base", "robot": "robot_base"}
CAN = {"alice": {"code", "dev", "prod"}, "bob": {"code", "dev"}, "ci": {"code", "prod"}, "robot": {"code"}}
KIND_COL = {"code": BLUE, "dev": MAG, "prod": AMBER}
KEYIDS = {"alice": "92160ce5…", "bob": "ba89279c…", "ci": "21a09fd7…", "robot": "f9b720bf…"}
t_l14 = ls("l14")
t_l15 = ls("l15")
t_keyholders = wt("l15", "keyholders")
t_l16 = ls("l16")
t_iroh = wt("l16", "iroh")
t_dial = wt("l16", "dial")
t_server = wt("l16", "server")
for k in range(14):
    ev(wt("l13", "sends") + k * 0.18, "blip", 0.35, (-0.5, 0, 0.5, 0)[k % 4])
ev(t_l14, "cut", 0.5)
ev(t_l15, "cut", 0.4)
ev(t_keyholders, "unlock", 0.9, 0.4)
ev(t_l16, "cut", 0.4)
ev(t_iroh, "pop", 0.7)
ev(t_dial, "dial", 0.7, -0.2)
ev(t_server, "buzz_soft", 0.6)


def node(c, t, g, x, y, h=210, pose=None, alpha=1.0, gray=False, label=True, dim=0.0):
    c.drawOval(skia.Rect.MakeXYWH(x - 120, y - 26, 240, 52), fill(mix(PANEL, INK, dim), alpha))
    c.drawOval(skia.Rect.MakeXYWH(x - 120, y - 26, 240, 52), stroke(LINE, 3, alpha))
    clay(c, g, pose or NODE_POSE[g], x, y, h, t, alpha=alpha * (1 - 0.55 * dim), shadow=None, seed=int(hash01("node", g) * 7))
    if label:
        text(c, {"alice": "Alice", "bob": "Bob", "ci": "CI runner", "robot": "agent sandbox"}[g], x, y + 64, 26, PAPER, alpha * (1 - 0.5 * dim), 600)


def mesh(c, t, nodes, a=1.0, flow=True):
    names = list(nodes)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            (x0, y0), (x1, y1) = nodes[names[i]], nodes[names[j]]
            p = stroke(LINE, 3, a)
            p.setPathEffect(skia.DashPathEffect.Make([10, 12], -t * 60 if flow else 0))
            c.drawLine(x0, y0 - 40, x1, y1 - 40, p)


def stream(c, t, t0, t1, src, dsts, kinds=("dev", "prod", "code"), every=0.22, travel=0.9, size=34):
    """Boxes leave src for each dst; color on arrival depends on who can open them."""
    sx, sy = NODES[src]
    n = int((min(t, t1) - t0) / every) + 1 if t >= t0 else 0
    piles = {d: [] for d in dsts}
    for i in range(max(0, n)):
        ts = t0 + i * every
        kind = kinds[i % len(kinds)]
        for j, d in enumerate(dsts):
            dx, dy = NODES[d]
            k = (t - ts - j * 0.05) / travel
            if k < 0:
                continue
            if k < 1:
                kk = in_out(k)
                x = lerp(sx, dx, kk)
                y = lerp(sy - 40, dy - 40, kk) - math.sin(kk * math.pi) * 40
                rd = 1.0 if kind in CAN[src] else 0.0
                rd = lerp(rd, 1.0 if kind in CAN[d] else 0.0, smooth((kk - 0.75) / 0.25))
                sealed_box(c, x, y, size, KIND_COL[kind], readable=rd, t=t)
            else:
                piles[d].append(kind)
    for d, kinds_ in piles.items():
        dx, dy = NODES[d]
        for m, kind in enumerate(kinds_[-9:]):
            col_i, row_i = m % 3, m // 3
            bx = dx + 150 + col_i * 40
            by = dy - 150 + row_i * 40
            sealed_box(c, bx, by, 34, KIND_COL[kind], readable=1.0 if kind in CAN[d] else 0.0, t=t)


def sc_share(c, t):
    if t_l14 <= t < t_l15:
        host_on_set(c, t, "host_surprised", x=960, feet=1100, height=1000, talk=False)
        return
    if t_l15 <= t < t_l16:
        # one box, two people: same bytes, different keys
        digital_bg(c, t)
        x0, x1 = 560, 1360
        y = 500
        unlock = out_cubic(prog(t, t_keyholders, t_keyholders + 0.5))
        for side, (x, g, rd) in enumerate([(x0, "robot", 0.0), (x1, "bob", unlock)]):
            rrect(c, x - 300, 180, 600, 640, 30, PANEL, 1, line=LINE, lw=2)
            avatar(c, g, x, 270, 56, t, ring=MAG if rd > 0.5 else LINE, gray=(g == "robot"))
            text(c, "agent sandbox" if g == "robot" else "Bob", x, 362, 28, PAPER, 1, 600)
            sealed_box(c, x, y + 90, 210, MAG, readable=rd, t=t)
            if side == 1 and unlock > 0:
                for i, (k_, v_) in enumerate([("STRIPE_KEY", "sk_live_51Hx…"), ("DATABASE_URL", "postgres://…")]):
                    text(c, f"{k_}={v_}", x, 760 + i * 36 - 0, 22, MAG, unlock, 600, "mono")
            if side == 0:
                text(c, "can't open it, so it's harmless", x, 770, 24, DIM, out_cubic(prog(t, wt("l15", "anyone"), wt("l15", "anyone") + 0.3)), 500)
        text(c, "same bytes", W / 2, 520, 26, DIM, 1, 500)
        line(c, x0 + 140, 590, x1 - 140, 590, LINE, 3, 1, dash=[8, 10])
        caption(c, "colored  =  you can open it     ·     gray  =  you hold it, but can't", t, wt("l15", "safe"), le("l15") + 0.3,
                y=H - 80, size=34, accent=True)
        return
    digital_bg(c, t)
    zoom = 1.0
    mesh(c, t, NODES, 1.0)
    if t >= t_l16:
        # iroh: dial by key, no server in the middle
        sa = out_back(prog(t, t_l16, t_l16 + 0.3)) * (1 - prog(t, t_server + 0.5, t_server + 0.9))
        if sa > 0:
            icon_server(c, 960, 600, 90 * sa, DIM, clamp(sa))
            icon_cross(c, 960, 600, 120, RED, clamp(sa), prog(t, t_server - 0.05, t_server + 0.25))
        ia = out_back(prog(t, t_iroh - 0.05, t_iroh + 0.3))
        if ia > 0:
            w = text_w("iroh · QUIC, peer to peer", 26, 600, "mono") + 40
            rrect(c, 960 - w / 2, 150 - 26, w, 52, 26, INK, clamp(ia), line=PAPER, lw=2.5)
            text(c, "iroh · QUIC, peer to peer", 960, 159, 26, PAPER, clamp(ia), 600, "mono")
        ka = out_cubic(prog(t, wt("l16", "key") - 0.2, wt("l16", "key") + 0.2))
        for g, (x, y) in NODES.items():
            if ka > 0:
                w = text_w(KEYIDS[g], 20, 600, "mono") + 26
                rrect(c, x - w / 2, y + 82, w, 34, 17, PANEL, ka, line=GOLD, lw=2)
                text(c, KEYIDS[g], x, y + 105, 20, GOLD, ka, 600, "mono")
        dp = prog(t, t_dial, t_dial + 0.8)
        if dp > 0:
            (bx, by), (ax, ay) = NODES["bob"], NODES["alice"]
            line(c, bx, by - 40, lerp(bx, ax, out_cubic(dp)), lerp(by - 40, ay - 40, out_cubic(dp)), GOLD, 6, 0.9)
            if dp > 0.2:
                text(c, "dial 92160ce5…", (bx + ax) / 2 - 40, (by + ay) / 2 - 70, 24, GOLD, prog(dp, 0.2, 0.4), 600, "mono")
    for g, (x, y) in NODES.items():
        pose = "robot_puzzled" if (g == "robot" and t > le("l13") - 0.8 and t < t_l16) else None
        node(c, t, g, x, y, pose=pose)
    if t < t_l16:
        stream(c, t, wt("l13", "sends") - 0.3, le("l13") + 0.1, "alice", ["bob", "ci", "robot"])
    caption(c, "every peer gets every box", t, wt("l13", "every", 1), le("l13"), y=H - 50, size=34, accent=True)


# ═════════════════════════════════════════════════════════════════ S5 post-quantum
t_last = wt("p17", "last")
t_pq = wt("p17", "post-quantum")
t_classic = wt("p17", "classic")
t_braid = wt("p17", "attacker")
t_xw = wt("p17", "both")
t_record = wt("l18", "record")
t_tomorrow = wt("l18", "tomorrow")
ev(ls("p17"), "whoosh", 0.4)
ev(t_last, "lock", 0.8)
ev(t_classic, "pop", 0.6, -0.5)
ev(t_pq, "pop", 0.6, 0.5)
ev(t_braid - 0.1, "twist", 0.8)
ev(t_record, "rec", 0.6, -0.5)
ev(wt("l18", "quantum"), "zap", 0.7, 0.5)
ev(t_tomorrow + 0.25, "deflect", 0.9, 0.3)


def sc_pq(c, t):
    digital_bg(c, t)
    if t >= ls("p19") - 0.15:
        pq_suite(c, t)
        return
    t0 = ls("p17")
    if t < t_last:
        # boxes everywhere
        for i in range(46):
            ang = hash01("pqa", i) * math.tau
            r = 120 + hash01("pqr", i) * 700
            k = out_cubic(prog(t, t0 + hash01("pqt", i) * 0.8, t0 + 0.6 + hash01("pqt", i) * 0.8))
            x = 960 + math.cos(ang) * r * 1.2 * k
            y = 540 + math.sin(ang) * r * 0.6 * k
            kind = ("dev", "prod", "code")[i % 3]
            sealed_box(c, x, y, 30 + 16 * hash01("pqs", i), KIND_COL[kind], readable=0.0, a=k, t=t, rot=(hash01("rot", i) - 0.5) * 30)
        caption(c, "copies end up everywhere", t, wt("p17", "everywhere") - 0.2, t_last, y=H - 70, size=36, accent=True)
        return
    cx, cy = 960, 520
    lockp = out_back(prog(t, t_last - 0.05, t_last + 0.35))
    braid = in_out(prog(t, t_braid - 0.2, t_braid + 0.9))
    # left: elliptic curve (classic)
    ca = out_cubic(prog(t, t_classic - 0.1, t_classic + 0.4)) * (1 - braid)
    if ca > 0:
        ox, oy = 430, 520
        # y^2 = x^3 - x + 1, both branches, as one closed-ish stroke
        r0 = -1.3247
        xs = [r0 + (2.0 - r0) * (i / 120) ** 2 for i in range(121)]
        pts = [(x, math.sqrt(max(0.0, x ** 3 - x + 1))) for x in xs]
        pth = skia.Path()
        allp = [(x, -y) for x, y in reversed(pts)] + pts[1:]
        for i, (x, y) in enumerate(allp):
            px, py = ox + x * 110, oy - y * 85 * ca
            (pth.moveTo if i == 0 else pth.lineTo)(px, py)
        c.drawPath(pth, stroke(BLUE, 7, ca))
        text(c, "ECDH P-384", ox, oy + 230, 34, BLUE, ca, 700, "mono")
        text(c, "elliptic curve · classic", ox, oy + 270, 24, DIM, ca, 500)
    pa = out_cubic(prog(t, t_pq - 0.1, t_pq + 0.4)) * (1 - braid)
    if pa > 0:
        ox, oy = 1490, 520
        for i in range(-3, 4):
            for j in range(-3, 4):
                x = ox + i * 46 + j * 14
                y = oy + j * 46
                circle(c, x, y, 5, MAG, pa * (0.5 + 0.5 * (i == 1 and j == -1)))
        line(c, ox, oy, ox + 46 + -14, oy - 46, MAG, 6, pa)
        text(c, "ML-KEM-1024", ox, oy + 230, 34, MAG, pa, 700, "mono")
        text(c, "lattice · post-quantum", ox, oy + 270, 24, DIM, pa, 500)
    if braid > 0:
        # two strands twist into the shackle
        for s_i, cc in enumerate([BLUE, MAG]):
            pth = skia.Path()
            for i in range(81):
                u = i / 80
                sx_ = lerp(430 if s_i == 0 else 1490, cx - 110 + u * 220, braid)
                ang = u * math.pi
                hx = cx + math.cos(math.pi - ang) * 110
                hy = cy - 120 - math.sin(ang) * 130
                wob = math.sin(u * 14 + s_i * math.pi + t * 6) * 10 * braid
                x = lerp(sx_, hx + wob * math.sin(ang), braid)
                y = lerp(520 + (u - 0.5) * 260, hy + wob * math.cos(ang), braid)
                (pth.moveTo if i == 0 else pth.lineTo)(x, y)
            c.drawPath(pth, stroke(cc, 12, 0.95))
    if lockp > 0:
        rrect(c, cx - 170 * lockp, cy - 110 * lockp, 340 * lockp, 250 * lockp, 40, mix(PANEL, GOLD, 0.42), clamp(lockp), line=GOLD, lw=5)
        circle(c, cx, cy + 10, 24 * lockp, INK, clamp(lockp))
        if braid <= 0:
            pth = skia.Path()
            pth.addArc(skia.Rect.MakeXYWH(cx - 110, cy - 250, 220, 260), 180, 180)
            c.drawPath(pth, stroke(PAPER, 14, clamp(lockp) * (1 - prog(t, t_braid - 0.3, t_braid))))
        text(c, "hybrid: break both, or nothing", cx, cy + 230, 40, GOLD, out_cubic(prog(t, t_xw, t_xw + 0.3)), 800)
    if t >= ls("l18"):
        ra = out_cubic(prog(t, t_record - 0.2, t_record + 0.3))
        icon_rec(c, 300, 220, 110 * ra, clamp(ra), t)
        text(c, "today: record everything", 300, 330, 26, DIM, ra, 500)
        for i in range(6):
            k = ((t - t_record) * 0.9 + i / 6) % 1
            if t > t_record:
                sealed_box(c, lerp(cx - 200, 380, k), lerp(cy, 240, k), 26, KIND_COL[("dev", "prod", "code")[i % 3]], 0.0, a=ra * (1 - k), t=t)
        qa = out_cubic(prog(t, wt("l18", "quantum") - 0.2, wt("l18", "quantum") + 0.3))
        icon_atom(c, 1620, 220, 120 * qa, PAPER, clamp(qa), t)
        text(c, "tomorrow: a quantum computer", 1620, 330, 26, DIM, qa, 500)
        bp = prog(t, t_tomorrow - 0.1, t_tomorrow + 0.6)
        if bp > 0:
            k = min(bp * 1.6, 1)
            line(c, 1560, 270, lerp(1560, cx + 150, k), lerp(270, cy - 80, k), MAG, 6, 1 - prog(bp, 0.6, 1))
            if bp > 0.6:
                glow(c, cx + 150, cy - 80, 90, PAPER, 0.6 * (1 - prog(bp, 0.6, 1)))
        caption(c, "harvest now, decrypt later:  still locked", t, t_tomorrow, le("l18") + 0.5, y=H - 70, size=36, accent=True)


def pq_suite(c, t):
    """p19: every change is signed; the suite (CNSA 2.0) as four plates, then the atom bounces off."""
    t_signed = wt("p19", "signed")
    t_alg = wt("p19", "algorithms")
    t_cnsa = wt("p19", "c")
    t_out = wt("p19", "outlast")
    cx = 960
    # a signed change: op card with a seal
    a = out_cubic(prog(t, ls("p19") - 0.15, ls("p19") + 0.2)) * (1 - prog(t, t_alg - 0.3, t_alg))
    if a > 0:
        rrect(c, cx - 300, 300, 600, 220, 24, PANEL, a, line=LINE, lw=3)
        text(c, "change:  add bob → dev", cx - 260, 380, 30, PAPER, a, 600, "mono", "left")
        text(c, "author:  alice · 92160ce5…", cx - 260, 430, 26, DIM, a, 500, "mono", "left")
        sp = out_back(prog(t, t_signed, t_signed + 0.35), 2.0)
        if sp > 0:
            c.save()
            c.translate(cx + 230, 500)
            c.rotate(-12)
            c.scale(sp, sp)
            circle(c, 0, 0, 74, mix(PANEL, GOLD, 0.35), a, line=GOLD, lw=5)
            text(c, "signed", 0, -4, 24, GOLD, a, 800)
            text(c, "ML-DSA-87", 0, 26, 18, GOLD, a, 600, "mono")
            c.restore()
    plates = [("ML-KEM-1024", "key exchange", MAG), ("ML-DSA-87", "signatures", GOLD), ("AES-256-GCM", "encryption", BLUE), ("SHA-384", "hashing", OK)]
    for i, (nm, role, cc) in enumerate(plates):
        k = out_back(prog(t, t_alg + i * 0.12, t_alg + 0.35 + i * 0.12))
        if k <= 0:
            continue
        x = 300 + i * 440
        y = 640 + (1 - k) * 60
        rrect(c, x - 190, y - 80, 380, 160, 22, mix(PANEL, cc, 0.14), clamp(k), line=cc, lw=3)
        text(c, nm, x, y + 2, 34, cc, clamp(k), 700, "mono")
        text(c, role, x, y + 46, 24, DIM, clamp(k), 500)
    ca = out_cubic(prog(t, t_cnsa - 0.1, t_cnsa + 0.3))
    if ca > 0:
        text(c, "CNSA 2.0", cx, 380, 96, PAPER, ca, 800, track=4)
        text(c, "via AWS-LC · the suite chosen to outlast quantum computers", cx, 450, 28, DIM, ca, 500)
    qa = out_cubic(prog(t, t_out - 0.3, t_out + 0.1))
    if qa > 0:
        icon_atom(c, 1640, 820, 100 * qa, PAPER, clamp(qa) * 0.9, t)
        bp = prog(t, t_out, t_out + 0.7)
        if bp > 0:
            k = min(bp * 1.6, 1)
            line(c, 1590, 800, lerp(1590, 1300, k), lerp(800, 560, k), MAG, 6, 1 - prog(bp, 0.6, 1))
            if bp > 0.6:
                glow(c, 1300, 560, 90, PAPER, 0.6 * (1 - prog(bp, 0.6, 1)))


ev(wt("p19", "signed"), "stamp", 0.8, 0.3)
for i in range(4):
    ev(wt("p19", "algorithms") + i * 0.12, "pop", 0.6, -0.6 + i * 0.4)
ev(wt("p19", "c"), "reveal", 0.6)
ev(wt("p19", "outlast") + 0.4, "deflect", 0.8, 0.4)


# ═════════════════════════════════════════════════════════════════ shared helpers (film v2)
FLOOR = 960
BOB_X, ALICE_X = 1640, 300


def floor(c, t, tint=None, tint_a=0.0):
    digital_bg(c, t, tint, tint_a)
    c.drawRect(skia.Rect.MakeXYWH(0, FLOOR, W, H - FLOOR), fill(INK2, 0.9))
    line(c, 0, FLOOR, W, FLOOR, LINE, 3)


def term(c, t, x, y, w, rows, title="alice@laptop", a=1.0, size=27, gap=50, accent=LINE, h=None):
    """A terminal: rows = [(t0, text, kind, color)]; kind 'cmd' types after a prompt, 'out' fades in."""
    vis = [r for r in rows if t >= r[0]]
    hh = h or (110 + gap * max(1, len(rows)))
    panel(c, x, y, w, hh, title, a, accent=accent)
    yy = y + 96
    for (t0, s, kind, cc) in rows:
        if t < t0:
            break
        if kind == "cmd":
            text(c, "$ " + typed(s, t, t0, 34), x + 36, yy, size, cc or PAPER, a, 500, "mono", "left")
        else:
            text(c, s, x + 36, yy, size * 0.9, cc or DIM, a * out_cubic(prog(t, t0, t0 + 0.25)), 500, "mono", "left")
        yy += gap
    return len(vis)


def chip(c, x, y, s, color, a=1.0, size=22, fill_a=0.18):
    w = text_w(s, size, 600, "mono") + 30
    rrect(c, x - w / 2, y - size * 0.95, w, size * 1.7, size * 0.85, mix(PANEL, color, fill_a), a, line=color, lw=2.5)
    text(c, s, x, y + size * 0.32, size, color if fill_a < 0.5 else INK, a, 600, "mono")
    return w


def group_slab(c, t, x, y, w, name, color, members, a=1.0, badge=None, h=150, gone=None, enter=None):
    """A group: colored slab with its members' heads. gone/enter: {member: progress} for animated leave/join."""
    if a <= 0:
        return
    rrect(c, x, y + 10, w, h, 24, (0, 0, 0), 0.4 * a, blur=14)
    rrect(c, x, y, w, h, 24, mix(PANEL, color, 0.14), a, line=color, lw=3, lalpha=a)
    rrect(c, x, y, 14, h, 7, color, a)
    text(c, name, x + 40, y + 48, 34, color, a, 700, align="left")
    icon_lock(c, x + w - 44, y + 40, 34, color, a)
    if badge:
        chip(c, x + w - 150, y + 44, badge, color, a, 20)
    for j, g in enumerate(members):
        ga = a
        dy = 0
        if gone and g in gone:
            ga *= 1 - gone[g]
            dy = -gone[g] * 60
        if enter and g in enter:
            ga *= enter[g]
        avatar(c, g, x + 70 + j * 84, y + h - 48 + dy, 32 * (0.5 + 0.5 * ga) if ga > 0 else 0, t, ring=color, alpha=clamp(ga), seed=j)


# ═════════════════════════════════════════════════════════════════ recap
t_r_lock = wt("r01", "lock")
t_r_hand = wt("r01", "hand")
t_r_keys = wt("r01", "keys")
t_r_week = wt("r02", "week")
ev(t_r_lock, "lock", 0.7, -0.5)
ev(t_r_hand, "whoosh", 0.5, 0)
ev(t_r_keys, "unlock", 0.7, 0.5)
ev(wt("r02", "watch"), "pop", 0.5)
for i in range(5):
    ev(t_r_week + 0.1 + i * 0.09, "tick", 0.5, -0.4 + i * 0.2)


def sc_recap(c, t):
    host_on_set(c, t, "host_explain" if t < ls("r02") else "host_base", x=560, feet=1030, height=860)
    steps = [(t_r_lock, "lock each layer"), (t_r_hand, "hand out the boxes"), (t_r_keys, "keys decide")]
    for i, (ti, lbl) in enumerate(steps):
        k = out_back(prog(t, ti - 0.1, ti + 0.3)) * (1 - prog(t, ls("r02") + 0.2, ls("r02") + 0.6))
        if k <= 0:
            continue
        x, y = 1030 + i * 300, 360
        rrect(c, x - 125, y - 125, 250, 250, 30, INK, 0.75 * clamp(k), line=LINE, lw=2)
        if i == 0:
            sealed_box(c, x, y - 15, 120 * k, MAG, readable=0.0, a=clamp(k), t=t)
        elif i == 1:
            for j in range(3):
                sealed_box(c, x - 60 + j * 60, y - 15 - (j == 1) * 20, 56 * k, (MAG, AMBER, BLUE)[j], readable=0.0, a=clamp(k), t=t)
        else:
            sealed_box(c, x - 40, y - 15, 90 * k, MAG, readable=smooth(prog(t, ti + 0.2, ti + 0.7)), a=clamp(k), t=t)
            icon_key(c, x + 55, y - 15, 54 * k, GOLD, clamp(k))
        text(c, f"{i + 1}  {lbl}", x, y + 95, 24, PAPER, clamp(k), 600)
    # one week: five days fall into a strip
    if t >= ls("r02"):
        for i, d in enumerate(["MON", "TUE", "WED", "THU", "FRI"]):
            k = out_back(prog(t, t_r_week + 0.1 + i * 0.09, t_r_week + 0.45 + i * 0.09))
            if k <= 0:
                continue
            x = 1010 + i * 176
            y = 420 - (1 - k) * 80
            rrect(c, x - 74, y - 90, 148, 180, 20, PAPER, clamp(k))
            rrect(c, x - 74, y - 90, 148, 46, 20, RED, clamp(k))
            text(c, d, x, y - 56, 24, PAPER, clamp(k), 800)
            text(c, str(12 + i), x, y + 44, 64, INK, clamp(k), 800)
        caption(c, "one week, one team", t, wt("r02", "watch"), le("r02") + 0.3, y=H - 90, size=38, accent=True)


# ═════════════════════════════════════════════════════════════════ team
t_alice = wt("w01", "alice")
t_monday = wt("w01", "monday")
TEAM = [("alice", "alice2_base", t_alice, "Alice", "runs the team", 470, MAG),
        ("bob", "bob2_wave", wt("w02", "bob"), "Bob", "starts tomorrow", 860, MAG),
        ("ci", "ci_base", wt("w02", "runner"), "CI runner", "deploys", 1230, AMBER),
        ("robot", "robot_base", wt("w02", "agent"), "AI agent", "helps write code", 1580, BLUE)]
for (_, _, ti, *_r) in TEAM:
    ev(ti, "pop", 0.7, (_r[2] - 960) / 960)
ev(t_alice - 0.3, "steps", 0.5, -0.5)


def sc_team(c, t):
    set_bg(c, t)
    for g, pose, ti, name, role, x, cc in TEAM:
        if g == "alice":
            walk = prog(q(t), ti - 0.6, ti + 0.4)
            xx = lerp(-200, x, out_cubic(walk))
            pose = "alice2_type" if t > t_monday + 0.3 else pose
            clay(c, g, pose, xx, 1000 - abs(math.sin(q(t) * math.pi * 4)) * 10 * (0 < walk < 1), 520, t, shadow="set")
            k = prog(t, ti + 0.2, ti + 0.5)
        else:
            k = out_back(prog(q(t), ti - 0.1, ti + 0.25))
            if k <= 0:
                continue
            h = {"bob": 520, "ci": 500, "robot": 470}[g]
            clay(c, g, pose, x, 1000, h * clamp(k, 0, 1.2), t, shadow="set", alpha=clamp(k * 2))
            k = prog(t, ti + 0.15, ti + 0.45)
        if k > 0:
            w = max(text_w(name, 34, 700), text_w(role, 24, 500)) + 50
            rrect(c, x - w / 2, 120, w, 112, 18, INK, 0.78 * k, line=cc, lw=3, lalpha=k)
            text(c, name, x, 168, 34, cc, k, 700)
            text(c, role, x, 210, 24, PAPER, k, 500)
    caption(c, "Monday morning", t, t_monday - 0.1, le("w01") + 0.2, y=H - 50, size=34, accent=True)


# ═════════════════════════════════════════════════════════════════ setup (Mon)
t_init = wt("s01", "init")
t_ident = wt("s01", "identity")
t_never = wt("s01", "never")
t_keychain = wt("s01", "keychain")
t_dev = wt("s02", "dev")
t_prodg = wt("s02", "prod")
t_rule = wt("s03", "rule")
t_two = wt("s03", "two")
t_thu = wt("s03", "thursday")
t_snap = wt("s04", "snapshot")
t_locked = wt("s04", "locked")
ev(t_init - 0.3, "type", 0.6, 0.4)
ev(t_ident, "pop", 0.6, 0.4)
ev(t_keychain, "lock", 0.7, -0.4)
ev(t_dev - 0.3, "type", 0.5, 0.4)
ev(t_dev + 0.2, "land", 0.6, 0.3)
ev(t_prodg + 0.2, "land", 0.6, 0.3)
ev(t_two, "ding", 0.7, 0.3)
ev(t_thu, "tick", 0.5, 0.6)
ev(t_snap - 0.2, "type", 0.5)
for k in range(5):
    ev(t_snap + 0.3 + k * 0.08, "zip", 0.35, 0.3)
ev(t_locked, "lock", 0.9, 0.3)


def sc_setup(c, t):
    floor(c, t)
    clay(c, "alice", "alice2_type", ALICE_X, FLOOR + 10, 470, t, shadow="digital")
    rows = [(t_init - 0.35, "tint init alice", "cmd", None),
            (t_ident, "✓ device alice · 92160ce5…", "out", OK),
            (t_never - 0.3, "  ML-KEM-1024 · P-384 · ML-DSA-87 keys", "out", None),
            (t_keychain - 0.2, "  vault: OS keychain + TPM", "out", None),
            (t_dev - 0.3, "tint group create dev", "cmd", None),
            (t_prodg - 0.2, "tint group create prod", "cmd", None),
            (t_rule + 0.2, "  prod: quorum 2 (default for prod)", "out", AMBER),
            (t_snap - 0.25, "tint snapshot", "cmd", None),
            (t_locked - 0.1, "✓ code · dev · prod sealed", "out", OK)]
    term(c, t, 600, 90, 760, rows, gap=46, h=520)
    # her keys stay inside the laptop
    ka = out_cubic(prog(t, t_ident, t_ident + 0.3))
    if ka > 0:
        x, y = 1630, 330
        rrect(c, x - 170, y - 120, 340, 240, 26, INK, 0.8 * ka, line=LINE, lw=2)
        icon_laptop(c, x, y + 10, 150, PAPER, ka)
        icon_key(c, x, y - 10, 50, GOLD, ka)
        lk = out_back(prog(t, t_keychain - 0.1, t_keychain + 0.3))
        if lk > 0:
            icon_lock(c, x + 70, y - 60, 46 * lk, GOLD, clamp(lk))
        text(c, "never leaves this laptop", x, y + 150, 24, DIM, prog(t, t_never, t_never + 0.3) * ka, 500)
    # the groups
    for name, cc, ti, yy in (("dev", MAG, t_dev, 700), ("prod", AMBER, t_prodg, 860)):
        k = out_cubic(prog(t, ti + 0.1, ti + 0.45))
        if k <= 0:
            continue
        badge = "quorum 2" if name == "prod" and t > t_rule + 0.2 else ("quorum 1" if name == "dev" and t > t_rule + 0.2 else None)
        group_slab(c, t, 600 + (1 - k) * 40, yy - 75 - (FLOOR - 900) * 0, 760, name, cc, ["alice"], k, badge=badge, h=130)
        if name == "prod":
            tw_ = prog(t, t_two - 0.05, t_two + 0.2) * (1 - prog(t, t_two + 1.2, t_two + 1.6))
            if tw_ > 0:
                rrect(c, 594, yy - 81, 772, 142, 28, None, tw_, line=AMBER, lw=6)
                for j in range(2):
                    circle(c, 1100 + j * 60, yy - 10, 20, None, tw_, line=AMBER, lw=4)
                text(c, "2 people must agree", 1290, yy + 0, 22, AMBER, tw_, 700)
        # snapshot: files fall into the groups and lock
        if t > t_snap + 0.2:
            for j in range(2 if name == "dev" else 1):
                fk = prog(t, t_snap + 0.3 + j * 0.1 + (name == "prod") * 0.25, t_snap + 0.9 + j * 0.1 + (name == "prod") * 0.25)
                if fk > 0:
                    bx = lerp(980, 1080 + j * 80, out_cubic(fk))
                    by = lerp(560, yy - 20, out_cubic(fk))
                    sealed_box(c, bx, by, 54, cc, readable=1.0 - 0.0 * fk, t=t)
    if t > t_thu - 0.1:
        k = out_back(prog(t, t_thu - 0.1, t_thu + 0.25)) * (1 - prog(t, le("s03") + 0.3, le("s03") + 0.7))
        if k > 0:
            c.save()
            c.translate(1580, 800)
            c.rotate(6)
            c.scale(k, k)
            rrect(c, -110, -90, 220, 180, 18, PAPER, 1)
            rrect(c, -110, -90, 220, 50, 18, RED, 1)
            text(c, "THU", 0, -55, 26, PAPER, 1, 800)
            text(c, "remember", 0, 30, 28, INK, 1, 700)
            c.restore()


# ═════════════════════════════════════════════════════════════════ join (Tue)
t_paste_chat = wt("j01", "pastes")
t_forever = wt("j01", "forever")
t_serve = wt("j02", "serve")
t_ticket = wt("j02", "ticket")
t_dials = wt("j02", "dials")
t_digits = wt("j03", "digits")
t_reads = wt("j03", "reads")
t_checks = wt("j03", "checks")
t_att = wt("j04", "attacker")
t_match = wt("j04", "match")
t_trick = wt("j04", "trick")
t_adds = wt("j05", "adds")
t_admin = wt("j05", "admin")
t_lights2 = wt("j05", "lights")
t_remote = wt("j06", "remotely")
t_card = wt("j06", "card")
t_safety = wt("j06", "safety")
t_call = wt("j06", "call")
ev(t_paste_chat, "type", 0.6, 0)
ev(t_paste_chat + 0.5, "pop", 0.6, 0)
ev(t_forever, "alarm", 0.6, 0)
ev(ls("j02"), "swish", 0.5)
ev(t_serve - 0.2, "type", 0.5, -0.5)
ev(t_ticket, "whoosh", 0.6, 0)
ev(t_dials, "dial", 0.8, 0.3)
ev(t_digits, "pop", 0.6, -0.4)
ev(t_digits + 0.1, "pop", 0.6, 0.4)
ev(t_checks + 0.2, "ding", 0.7, 0.5)
ev(t_att, "buzz_soft", 0.7, 0)
ev(t_match - 0.1, "buzz", 0.8, 0)
ev(t_trick, "chime", 0.6)
ev(t_adds - 0.2, "type", 0.5, -0.5)
ev(t_admin + 0.2, "key", 0.6, 0.4)
ev(t_lights2, "sparkle", 1.0, 0.5)
ev(t_card, "card", 0.7, 0.3)
ev(t_call, "dial", 0.5, 0)
PAIR = "4827-1950"
SAFETY = "30417 88265 10932 77401 52368 90114 63587 21049 85730 14962 47208 69351"


def bob_laptop(c, t, x, y, w, lit_dev, lit_prod, a=1.0, title="bob's laptop", extra=None):
    panel(c, x, y, w, 300, title, a)
    for i, (kind, rd) in enumerate([("code", 1.0), ("dev", lit_dev), ("prod", lit_prod)]):
        bx = x + w / 2 + (i - 1) * (w / 3.4)
        sealed_box(c, bx, y + 165, 110, KIND_COL[kind], readable=rd, a=a, t=t)
        text(c, kind, bx, y + 270, 24, DIM if rd < 0.5 else KIND_COL[kind], a, 600)


def sc_join(c, t):
    if t < ls("j02") + 0.1:
        # the old way: a .env pasted into chat, and it lives there forever
        digital_bg(c, t)
        x, y, w, h = 460, 120, 1000, 640
        panel(c, x, y, w, h, "#team-chat", 1)
        text(c, "# team-chat", x + 40, y + 96, 28, PAPER, 1, 700, align="left")
        line(c, x + 30, y + 124, x + w - 30, y + 124, LINE, 2)
        avatar(c, "bob", x + 70, y + 190, 30, t)
        text(c, "bob  9:01", x + 120, y + 180, 22, DIM, 1, 600, align="left")
        text(c, "hi all! first day :)  where do I get the env?", x + 120, y + 214, 26, PAPER, 1, 500, align="left")
        pk = out_cubic(prog(t, t_paste_chat - 0.1, t_paste_chat + 0.3))
        if pk > 0:
            avatar(c, "alice", x + 70, y + 300, 30, t, alpha=pk)
            text(c, "alice  9:03", x + 120, y + 290, 22, DIM, pk, 600, align="left")
            rrect(c, x + 120, y + 310, 760, 170, 14, INK, pk, line=LINE, lw=2)
            chat = ["DATABASE_URL=postgres://app:hunter2@db/app", "STRIPE_KEY=sk_live_51HxQ2aliceRealKey", "OPENAI_API_KEY=sk-proj-8fQx2LmZ"]
            for i, (s_, (_, _, cc)) in enumerate(zip(chat, ENV_LINES)):
                text(c, s_, x + 146, y + 360 + i * 44, 22, cc, pk, 500, "mono", "left")
        fk = prog(t, t_forever - 0.2, t_forever + 0.3)
        if fk > 0:
            glow(c, x + 500, y + 400, 380, RED, 0.25 * fk * (0.6 + 0.4 * math.sin(t * 10)))
            rrect(c, x + 116, y + 306, 768, 178, 16, None, fk, line=RED, lw=4)
            yrs = int(clamp((t - t_forever) / 1.2) * 3)
            text(c, ["still here: 1 day later", "still here: 1 year later", "still here: 3 years later", "still here: 3 years later"][yrs],
                 x + w / 2, y + 560, 30, RED, fk, 700)
            text(c, "searchable · in backups · in every export", x + w / 2, y + 604, 22, DIM, fk, 500)
        xk = prog(t, ls("j02") - 0.1, ls("j02") + 0.15)
        if xk > 0:
            icon_cross(c, 960, 440, 520, RED, 0.9, xk)
        return
    floor(c, t)
    apose = "alice2_type" if t < t_reads - 0.1 or t > t_adds - 0.3 else "alice2_approve" if t < t_reads + 1.4 else "alice2_base"
    clay(c, "alice", apose, ALICE_X, FLOOR + 10, 450, t, shadow="digital")
    bpose = "bob2_base"
    if t_checks - 0.1 <= t < t_att:
        bpose = "bob2_read"
    elif t_lights2 <= t < t_lights2 + 2.4:
        bpose = "bob2_joy"
    elif t >= t_card - 0.2:
        bpose = "bob2_read"
    clay(c, "bob", bpose, BOB_X, FLOOR + 10, 480, t, shadow="digital")
    if t < t_digits - 0.2:
        # tint serve → ticket → direct dial
        term(c, t, 470, 110, 560, [(t_serve - 0.25, "tint serve", "cmd", None), (t_serve + 0.5, "ticket: tint1qx8f…a7d", "out", GOLD)], size=26, h=230)
        tk = prog(t, t_ticket - 0.1, t_ticket + 0.8)
        if 0 < tk < 1:
            k = in_out(tk)
            chip(c, lerp(760, BOB_X - 120, k), lerp(330, 520, k) - math.sin(k * math.pi) * 140, "ticket", GOLD, 1)
        dk = prog(t, t_dials, t_dials + 0.7)
        if dk > 0:
            p0, p1 = (BOB_X - 120, 560), (ALICE_X + 150, 560)
            line(c, p0[0], p0[1], lerp(p0[0], p1[0], out_cubic(dk)), lerp(p0[1], p1[1], out_cubic(dk)), GOLD, 7, 0.95)
            if dk > 0.5:
                chip(c, 960, 520, "iroh · direct, no server", GOLD, prog(dk, 0.5, 0.8), 22)
        return
    # pairing codes on both screens
    mid = t_att <= t < t_trick
    ac, bc = PAIR, PAIR
    bad = mid and t >= t_match - 0.25
    if bad:
        bc = "7731-0264"
    for side, (x, code) in enumerate([(ALICE_X + 340, ac), (BOB_X - 340, bc)]):
        if t >= t_adds - 0.2:
            break
        k = out_back(prog(t, t_digits - 0.2 + side * 0.1, t_digits + 0.15 + side * 0.1))
        if k <= 0:
            continue
        cc = RED if bad and side == 1 else GOLD
        rrect(c, x - 190, 190, 380, 220, 26, PANEL, clamp(k), line=cc, lw=3)
        text(c, "pairing code", x, 250, 22, DIM, clamp(k), 500)
        text(c, code, x, 340, 58 * k, cc, clamp(k), 800, "mono")
        if side == 0 and t_reads <= t < t_att:
            ba = prog(t, t_reads, t_reads + 0.2)
            rrect(c, ALICE_X - 40, 450, 300, 70, 35, PAPER, ba)
            text(c, "“4827… 1950”", ALICE_X + 110, 496, 26, INK, ba, 700)
        if side == 1 and t_checks + 0.1 <= t < t_att:
            icon_check(c, x + 150, 210, 54, OK, prog(t, t_checks + 0.1, t_checks + 0.3))
    if mid:
        ta = out_back(prog(q(t), t_att - 0.1, t_att + 0.3))
        clay(c, "thief", "thief_base", 960, FLOOR + 10, 380 * clamp(ta, 0, 1.1), t, shadow="digital", alpha=clamp(ta * 2))
        if t > t_att + 0.4:
            # swapped keys in the middle
            for j in range(2):
                kx = 960 + (j - 0.5) * 220 * math.sin((t - t_att) * 4)
                icon_key(c, kx, 560 + j * 50, 46, RED, 0.9)
        if bad:
            text(c, "codes don't match → stop", 960, 470, 34, RED, prog(t, t_match - 0.2, t_match + 0.1), 800)
    elif t >= t_trick and t < t_adds - 0.2:
        text(c, "same code on both screens = nobody in the middle", 960, 470, 30, OK, prog(t, t_trick, t_trick + 0.3), 700)
    if t >= t_adds - 0.3 and t < t_card - 0.25:
        term(c, t, 460, 90, 700, [(t_adds - 0.3, "tint group add dev bob", "cmd", None),
                                  (t_admin - 0.2, "tint group add prod bob --admin", "cmd", None)], size=24, gap=46, h=210)
        lit = smooth(prog(t, t_lights2, t_lights2 + 0.5))
        bob_laptop(c, t, 560, 340, 760, lit, lit)
        if 0 < lit < 1:
            for k in range(12):
                ang = k / 12 * math.tau
                r = 80 + 200 * lit
                circle(c, 940 + math.cos(ang) * r, 505 + math.sin(ang) * r * 0.6, 6 * (1 - lit), MAG, 1 - lit)
        kp = prog(t, t_admin + 0.2, t_admin + 1.0)
        if 0 < kp < 1:
            k = in_out(kp)
            icon_key(c, lerp(ALICE_X + 120, 940, k), lerp(420, 500, k) - math.sin(k * math.pi) * 160, 60, GOLD, 1)
    if t >= t_card - 0.25:
        # async: a public card + a 60-digit safety number read over a call
        ck = out_back(prog(t, t_card - 0.2, t_card + 0.25))
        if ck > 0:
            k = in_out(prog(t, t_card + 0.2, t_card + 1.2))
            cx = lerp(BOB_X - 250, ALICE_X + 330, k)
            c.save()
            c.translate(cx, 300 - math.sin(k * math.pi) * 60)
            c.rotate(-4 + 8 * k)
            c.scale(clamp(ck, 0, 1.2), clamp(ck, 0, 1.2))
            rrect(c, -150, -90, 300, 180, 18, PAPER, 1)
            avatar(c, "bob", -90, -20, 40, t)
            text(c, "bob", 10, -26, 30, INK, 1, 800, align="left")
            text(c, "public card", 10, 8, 20, (90, 96, 110), 1, 600, align="left")
            text(c, "tintcard1q…", -120, 66, 20, (90, 96, 110), 1, 500, "mono", "left")
            c.restore()
        sk = out_cubic(prog(t, t_safety - 0.2, t_safety + 0.3))
        if sk > 0:
            rrect(c, 470, 520, 980, 250, 24, PANEL, sk, line=GOLD, lw=3)
            text(c, "safety number", 960, 570, 22, DIM, sk, 500)
            groups = SAFETY.split()
            for i, gname in enumerate(groups):
                n = int(clamp((t - t_safety) / 1.2) * len(groups) + 0.999)
                if i >= n:
                    break
                text(c, gname, 530 + (i % 6) * 146, 640 + (i // 6) * 56, 32, GOLD, sk, 700, "mono", "left")
        pk = out_back(prog(t, t_call - 0.1, t_call + 0.3))
        if pk > 0:
            chip(c, 960, 830, "compared on a call  →  tint trust", OK, clamp(pk), 24)


# ═════════════════════════════════════════════════════════════════ work (Tue): run + leak guard
t_runs = wt("l21", "runs")
t_disk = wt("l21", "disk")
t_paste = wt("l22", "pastes")
t_refused = wt("l22", "Refused")
t_exact = wt("l22", "exact")
ev(t_runs, "type", 0.6, 0.3)
ev(wt("l21", "flow"), "zip", 0.6, 0.3)
ev(t_disk, "thud", 0.5, 0.3)
ev(t_paste - 0.2, "type", 0.7, 0.3)
ev(t_refused, "buzz", 1.0, 0.2)
ev(t_exact, "ding", 0.7, 0.2)


def sc_work(c, t):
    floor(c, t)
    clay(c, "alice", "alice2_base", ALICE_X - 60, FLOOR + 10, 400, t, shadow="digital", alpha=0.95)
    if t < t_paste - 0.3:
        x, y, w, h = 560, 110, 920, 440
        panel(c, x, y, w, h, "bob@laptop", 1)
        text(c, "$ " + typed("tint run -- pnpm dev", t, t_runs, 30), x + 40, y + 100, 30, PAPER, 1, 500, "mono", "left")
        sealed_box(c, x + 130, y + 230, 110, MAG, readable=1.0, t=t)
        text(c, "dev layer", x + 130, y + 325, 22, MAG, 1, 600)
        rrect(c, x + 560, y + 160, 300, 140, 22, mix(PANEL, OK, 0.12), 1, line=OK, lw=3)
        icon_gear(c, x + 620, y + 230, 54, OK, 1)
        text(c, "pnpm dev", x + 760, y + 240, 28, PAPER, 1, 600, "mono")
        for i, k_ in enumerate(["STRIPE_KEY", "DATABASE_URL"]):
            k = prog(t, wt("l21", "flow") + i * 0.2, wt("l21", "flow") + 0.8 + i * 0.2)
            if k > 0:
                xx = lerp(x + 200, x + 560, in_out(min(k, 1)))
                yy = y + 210 + i * 44
                w_ = text_w(k_, 18, 600, "mono") + 22
                rrect(c, xx - w_ / 2, yy - 17, w_, 34, 10, MAG, clamp(k * 3) * (1 - prog(k, 0.92, 1)))
                text(c, k_, xx, yy + 6, 18, INK, clamp(k * 3) * (1 - prog(k, 0.92, 1)), 700, "mono")
        dk = out_cubic(prog(t, t_disk - 0.3, t_disk + 0.2))
        if dk > 0:
            icon_disk(c, x + 710, y + 375, 60 * dk, DIM, clamp(dk))
            text(c, ".env on disk:  none", x + 560, y + 383, 24, PAPER, clamp(dk), 600, "mono", "right")
            icon_check(c, x + 800, y + 373, 40, OK, prog(t, t_disk + 0.1, t_disk + 0.3))
    else:
        x, y, w, h = 500, 110, 980, 500
        dx, dy = shake(t, t_refused, 18)
        c.save()
        c.translate(dx, dy)
        panel(c, x, y, w, h, "src/config.ts", 1, accent=mix(LINE, RED, prog(t, t_refused, t_refused + 0.1)))
        lines_ = ["import Stripe from 'stripe'", "", "export const STRIPE ="]
        for i, s in enumerate(lines_):
            text(c, f"{i + 1}", x + 50, y + 110 + i * 52, 26, DIM, 1, 500, "mono", "right")
            text(c, s, x + 80, y + 110 + i * 52, 26, PAPER, 1, 500, "mono", "left")
        key_s = typed("  'sk_live_51HxQ2aliceRealKey'", t, t_paste - 0.25, 40)
        text(c, "4", x + 50, y + 266, 26, DIM, 1, 500, "mono", "right")
        rf = prog(t, t_refused, t_refused + 0.12)
        kw = text(c, key_s, x + 80, y + 266, 26, mix(AMBER, RED, rf), 1, 600, "mono", "left")
        if rf > 0:
            rrect(c, x + 110, y + 230, kw - 20, 50, 8, None, rf, line=RED, lw=3)
            bw = text_w("snapshot refused", 46, 800) + 70
            sc = out_back(rf, 2.2)
            c.save()
            c.translate(x + w / 2, y + 400)
            c.scale(sc, sc)
            rrect(c, -bw / 2, -50, bw, 90, 20, RED, 0.95)
            text(c, "snapshot refused", 0, 16, 46, PAPER, 1, 800)
            c.restore()
        c.restore()
        ex = out_cubic(prog(t, t_exact - 0.6, t_exact))
        if ex > 0:
            tx, ty = 560, 740
            rrect(c, tx - 40, ty - 50, 760, 90, 18, mix(PANEL, MAG, 0.15), ex, line=MAG, lw=3)
            text(c, "dev:  STRIPE_KEY = sk_live_51HxQ2aliceRealKey", tx, ty + 6, 24, PAPER, ex, 600, "mono", "left")
            line(c, x + 400, y + 290, tx + 300, ty - 50, MAG, 4, ex, dash=[10, 8])
            text(c, "exact match", tx + 520, ty - 70, 26, MAG, ex, 700)
    bpose = "bob2_base"
    if t >= t_paste:
        bpose = "bob2_oops" if t < t_exact + 1.0 else "bob2_base"
    elif t_runs + 1.2 < t < t_disk + 1.5:
        bpose = "bob2_joy"
    clay(c, "bob", bpose, BOB_X, FLOOR + 10, 470, t, shadow="digital")


# ═════════════════════════════════════════════════════════════════ mailbox (Wed)
t_asleep = wt("m01", "asleep")
t_newkey = wt("m01", "new")
t_awake = wt("m02", "awake")
t_remote2 = wt("m02", "remote")
t_parks = wt("m03", "parks")
t_hidden = wt("m03", "hidden")
t_single = wt("m03", "single")
t_pulls = wt("m04", "pulls")
t_lit = wt("m04", "lights")
t_online = wt("m04", "online")
ev(t_asleep, "shimmer", 0.4, -0.5)
ev(t_newkey, "pop", 0.6, -0.5)
ev(wt("m02", "peer"), "dial", 0.6, 0.4)
ev(t_awake, "buzz_soft", 0.7, -0.2)
ev(t_remote2, "reveal", 0.7, 0)
for k in range(4):
    ev(t_parks + k * 0.15, "blip", 0.4, -0.3)
ev(t_single, "lock", 0.7)
for k in range(3):
    ev(t_pulls + k * 0.2, "blip", 0.4, 0.4)
ev(t_lit, "sparkle", 0.9, 0.5)
ev(t_online, "ding", 0.6)
GIT = (960, 330)


def git_server(c, t, a, label=True, n_boxes=0, readable_for=None):
    x, y = GIT
    rrect(c, x - 200, y - 130, 400, 260, 28, mix(PANEL, PAPER, 0.06), a, line=PAPER, lw=3)
    icon_server(c, x - 120, y - 20, 90, PAPER, a)
    if label:
        text(c, "git remote", x + 40, y - 70, 32, PAPER, a, 700)
        text(c, "always on", x + 40, y - 34, 22, OK, a, 600)
    for i in range(n_boxes):
        sealed_box(c, x - 10 + (i % 3) * 66, y + 30 + (i // 3) * 66, 54, (MAG, BLUE, AMBER)[i % 3], readable=0.0, a=a, t=t)


def sc_mailbox(c, t):
    night = smooth(prog(t, ls("m01") - 0.3, ls("m01") + 0.6))
    floor(c, t)
    # left half: night at Alice's
    c.drawRect(skia.Rect.MakeXYWH(0, 0, W / 2 - 200, FLOOR), fill((10, 14, 40), 0.55 * night))
    circle(c, 160, 150, 46, PAPER, 0.85 * night)
    circle(c, 182, 136, 42, (18, 22, 46), 0.95 * night)
    text(c, "Alice · 3:04 am", 330, 240, 26, DIM, night, 600)
    text(c, "Bob · 12:04 pm", BOB_X, 240, 26, DIM, night, 600)
    circle(c, BOB_X + 150, 150, 40, GOLD, 0.7 * night)
    clay(c, "alice", "alice2_sleep", ALICE_X, FLOOR + 10, 440, t, shadow="digital")
    if night > 0.5:
        for k in range(3):
            ph = ((t * 0.6) + k / 3) % 1
            text(c, "z", ALICE_X + 120 + ph * 80, 480 - ph * 160, 30 + 20 * ph, DIM, (1 - ph) * night, 800)
    bpose = "bob2_base" if t < t_lit else "bob2_joy" if t < t_lit + 2.0 else "bob2_base"
    clay(c, "bob", bpose, BOB_X, FLOOR + 10, 470, t, shadow="digital")
    # the new key she added last night
    nk = out_back(prog(t, t_newkey - 0.1, t_newkey + 0.3))
    if nk > 0 and t < t_parks:
        token(c, ALICE_X + 330, 560, "OPENAI_API_KEY", MAG, clamp(nk), scale=0.55)
        text(c, "added last night", ALICE_X + 330, 620, 22, DIM, clamp(nk), 500)
    # peer to peer: dial Alice… asleep
    dp = prog(t, wt("m02", "peer"), wt("m02", "peer") + 0.6) * (1 - prog(t, t_remote2 - 0.4, t_remote2))
    if dp > 0:
        p0, p1 = (BOB_X - 140, 600), (ALICE_X + 160, 600)
        k = out_cubic(min(1, dp))
        line(c, p0[0], p0[1], lerp(p0[0], p1[0], k), p1[1], GOLD, 6, 0.9 * dp, dash=[14, 10])
        if t > t_awake - 0.1:
            icon_cross(c, ALICE_X + 220, 600, 90, RED, dp, prog(t, t_awake - 0.1, t_awake + 0.2))
            text(c, "asleep", ALICE_X + 220, 680, 24, RED, dp, 700)
    # the git remote: always on
    ga = out_back(prog(t, t_remote2 - 0.15, t_remote2 + 0.3))
    if ga > 0:
        nb = int(clamp((t - t_parks) / 0.6) * 6) if t > t_parks else 0
        git_server(c, t, clamp(ga), n_boxes=nb)
        if t > t_parks - 0.2 and t < t_parks + 1.0:
            # last night's push, replayed: boxes leave Alice's laptop for the remote
            for i in range(6):
                k = prog(t, t_parks - 0.2 + i * 0.1, t_parks + 0.4 + i * 0.1)
                if 0 < k < 1:
                    kk = in_out(k)
                    sealed_box(c, lerp(ALICE_X + 120, GIT[0], kk), lerp(640, GIT[1] + 40, kk) - math.sin(kk * math.pi) * 100, 44,
                               (MAG, BLUE, AMBER)[i % 3], readable=1 - kk, t=t)
        ha = out_cubic(prog(t, t_hidden - 0.1, t_hidden + 0.3))
        if ha > 0:
            chip(c, GIT[0], GIT[1] + 180, "refs/tint/data  (hidden ref)", PAPER, ha, 22)
        sa = out_cubic(prog(t, t_single - 0.3, t_single + 0.1)) * (1 - prog(t, t_pulls - 0.3, t_pulls))
        if sa > 0:
            text(c, "stores everything · opens nothing", GIT[0], GIT[1] - 170, 28, PAPER, sa, 700)
        # Bob pulls
        if t > t_pulls - 0.1:
            for i in range(3):
                k = prog(t, t_pulls - 0.1 + i * 0.2, t_pulls + 0.7 + i * 0.2)
                if k <= 0:
                    continue
                kk = in_out(min(k, 1))
                rd = smooth((kk - 0.75) / 0.25) * (1.0 if i != 2 else 0.0) if i < 2 else 0.0
                bx = lerp(GIT[0] + 60 * i, 1250 + i * 70, kk)
                by = lerp(GIT[1] + 40, 560, kk) - math.sin(kk * math.pi) * 90
                sealed_box(c, bx, by, 54, (MAG, BLUE, AMBER)[i], readable=rd, t=t)
            lk = out_back(prog(t, t_lit - 0.05, t_lit + 0.3))
            if lk > 0:
                token(c, 1320, 660, "OPENAI_API_KEY", MAG, clamp(lk), scale=0.55)
    caption(c, "no one else had to be online", t, t_online - 0.4, le("m04") + 0.3, y=H - 40, size=34, accent=True)


# ═════════════════════════════════════════════════════════════════ prod (Thu): quorum
t_cideploy = wt("q01", "deploy")
t_proposal = wt("q02", "proposal")
t_waits = wt("q02", "waits")
t_stolen = wt("q03", "stolen")
t_thief = wt("q03", "thief")
t_nothing = wt("q03", "nothing")
t_second = wt("q03", "second")
t_approves = wt("q04", "approves")
t_sigs = wt("q04", "signatures")
t_in = wt("q04", "in")
t_fetch = wt("q05", "fetch")
t_closed = wt("q05", "closed")
ev(t_cideploy, "pop", 0.6, 0.6)
ev(t_proposal, "card", 0.8, 0)
ev(t_waits, "tick", 0.5)
ev(t_stolen, "swish", 0.7, -0.4)
ev(t_thief, "steps", 0.6, -0.4)
ev(wt("q03", "adds"), "card", 0.6, 0)
ev(t_nothing, "buzz_soft", 0.8)
ev(t_second, "tick", 0.6, 0.5)
ev(t_approves, "chime", 0.9, 0.5)
ev(t_sigs, "stamp", 0.7)
ev(t_in, "unlock", 0.9, 0.6)
for k in range(6):
    ev(t_fetch + k * 0.2, "blip", 0.35, 0.5)
ev(t_closed, "clap", 0.6, -0.5)


def proposal_card(c, t, x, y, title, n, need, a=1.0, ok=False, dead=0.0, who=()):
    if a <= 0:
        return
    cc = OK if ok else mix(PAPER, CIPHER, dead)
    rrect(c, x - 330, y - 110, 660, 220, 24, PANEL, a, line=cc, lw=3)
    text(c, "proposal", x - 290, y - 58, 22, DIM, a, 600, align="left")
    text(c, title, x - 290, y - 14, 32, cc, a, 700, "mono", "left")
    for j in range(need):
        filled = j < n
        cx = x - 270 + j * 90
        circle(c, cx, y + 58, 32, mix(PANEL, cc, 0.25) if filled else PANEL, a, line=cc, lw=4)
        if filled and j < len(who):
            avatar(c, who[j], cx, y + 58, 28, t, alpha=a, gray=(who[j] == "thief" and dead > 0.5))
    status = "applied ✓" if ok else f"{n} / {need} approvals"
    text(c, status, x + 290, y + 70, 30, OK if ok else (RED if dead > 0.5 else AMBER), a, 700, align="right")


def sc_prod(c, t):
    floor(c, t)
    thief_on = t_stolen - 0.1 <= t < t_approves - 0.6
    # Alice (or the thief holding her laptop)
    if thief_on:
        clay(c, "thief", "thief_base", ALICE_X, FLOOR + 10, 420, t, shadow="digital")
        text(c, "alice's stolen laptop", ALICE_X, FLOOR + 50, 22, RED, prog(t, t_stolen, t_stolen + 0.3), 600)
    else:
        apose = "alice2_close" if t > t_closed - 0.4 else "alice2_type"
        clay(c, "alice", apose, ALICE_X, FLOOR + 10, 440, t, shadow="digital", alpha=1 - 0.4 * prog(t, t_closed - 0.2, t_closed + 0.3))
        if t > t_closed - 0.2:
            text(c, "offline  z z", ALICE_X, 450, 26, DIM, prog(t, t_closed - 0.2, t_closed + 0.2), 600)
    clay(c, "ci", "ci_base", 1700, FLOOR + 10, 400, t, shadow="digital")
    bob_in = t >= t_approves - 0.6
    if bob_in:
        bk = out_back(prog(q(t), t_approves - 0.6, t_approves - 0.2))
        clay(c, "bob", "bob2_approve" if t > t_approves - 0.1 and t < t_in + 1.5 else "bob2_base", 1280, FLOOR + 10, 420 * clamp(bk, 0, 1.1), t,
             shadow="digital", alpha=clamp(bk * 2))
    # the prod group
    enter_ci = out_back(prog(t, t_in, t_in + 0.4)) if t >= t_in else 0
    members = ["alice", "bob"] + (["ci"] if enter_ci > 0 else [])
    group_slab(c, t, 560, 90, 800, "prod", AMBER, members, 1, badge="quorum 2", h=150, enter={"ci": enter_ci})
    # the proposal(s)
    if t >= t_proposal - 0.2 and not thief_on:
        a = out_back(prog(t, t_proposal - 0.2, t_proposal + 0.2))
        n = 2 if t >= t_approves else 1
        okp = t >= t_in
        proposal_card(c, t, 960, 420, "add ci-runner (agent)", n, 2, clamp(a), ok=okp, who=("alice", "bob"))
        if not okp and t > t_waits:
            pulse = 0.5 + 0.5 * math.sin(t * 6)
            circle(c, 960 - 180, 478, 36 + 4 * pulse, None, 0.8, line=AMBER, lw=3)
    if thief_on:
        a = out_back(prog(t, wt("q03", "adds") - 0.1, wt("q03", "adds") + 0.25))
        dead = prog(t, t_nothing, t_nothing + 0.4)
        proposal_card(c, t, 960, 420, "add thief → prod", 1, 2, clamp(a), dead=dead, who=("thief",))
        if dead > 0:
            sk = out_back(prog(t, t_second - 0.05, t_second + 0.3))
            if sk > 0:
                circle(c, 960 - 180, 478, 40 * sk, None, clamp(sk), line=RED, lw=5)
                text(c, "needs a second person", 960 - 180, 560, 26, RED, clamp(sk), 700)
            text(c, "nothing happens", 960, 640, 40, RED, dead, 800)
    if t >= t_sigs - 0.1 and t < t_fetch:
        sa = out_back(prog(t, t_sigs - 0.1, t_sigs + 0.3))
        for j, g in enumerate(["alice", "bob"]):
            c.save()
            c.translate(800 + j * 320, 680)
            c.rotate(-8 + 16 * j)
            c.scale(clamp(sa, 0, 1.2), clamp(sa, 0, 1.2))
            circle(c, 0, 0, 62, mix(PANEL, GOLD, 0.3), 1, line=GOLD, lw=4)
            text(c, g, 0, 0, 24, GOLD, 1, 800)
            text(c, "ML-DSA", 0, 28, 16, GOLD, 1, 600, "mono")
            c.restore()
    if t >= t_fetch - 0.2:
        # CI pulls prod boxes from anyone (Bob, the git remote) while Alice is offline
        srcs = [(1280, 640), (960, 250)]
        for i in range(8):
            k = prog(t, t_fetch - 0.2 + i * 0.22, t_fetch + 0.6 + i * 0.22)
            if 0 < k < 1:
                sx, sy = srcs[i % 2]
                kk = in_out(k)
                sealed_box(c, lerp(sx, 1660, kk), lerp(sy, 640, kk) - math.sin(kk * math.pi) * 70, 42, AMBER, readable=smooth((kk - 0.7) / 0.3), t=t)
        chip(c, 1500, 520, "wrapped for CI", AMBER, prog(t, t_fetch, t_fetch + 0.3), 22)


# ═════════════════════════════════════════════════════════════════ dag (an aside)
t_wait = wt("d01", "wait")
t_twoad = wt("d01", "admins")
t_moment = wt("d01", "moment")
t_seen = wt("d02", "seen")
t_tree = wt("d02", "tree")
t_sorts = wt("d03", "sorts")
t_same = wt("d03", "same")
t_everywhere = wt("d03", "everywhere")
t_removes = wt("d04", "removes")
t_wins = wt("d04", "wins")
ev(t_twoad, "cut", 0.4)
ev(t_moment, "pop", 0.7, -0.5)
ev(t_moment + 0.05, "pop", 0.7, 0.5)
ev(t_seen, "tick", 0.5)
ev(t_tree, "shimmer", 0.6)
ev(t_sorts, "zip", 0.7)
for k in range(4):
    ev(t_everywhere + k * 0.1, "ding", 0.4, -0.6 + k * 0.4)
ev(t_removes, "pop", 0.6)
ev(t_wins, "strike", 0.8)
OPS = {  # id: (label, author, x, y, parents)
    "c": ("create prod", "alice", 300, 540, []),
    "b": ("add bob", "alice", 560, 540, ["c"]),
    "i": ("add ci", "bob", 820, 540, ["b"]),
    "x": ("add carol", "alice", 1100, 400, ["i"]),
    "y": ("rotate key", "bob", 1100, 680, ["i"]),
}
ORDER = ["c", "b", "i", "x", "y"]


def op_chip(c, t, x, y, label, author, a, gray=False, strike=0.0, scale=1.0):
    w = (text_w(label, 24, 600, "mono") + 96) * scale
    cc = CIPHER if gray else (MAG if author == "alice" else GOLD if author == "bob" else RED)
    rrect(c, x - w / 2, y - 34 * scale, w, 68 * scale, 34 * scale, mix(PANEL, cc, 0.16), a, line=cc, lw=3)
    avatar(c, author, x - w / 2 + 34 * scale, y, 22 * scale, t, alpha=a, gray=gray)
    text(c, label, x + 22 * scale, y + 8 * scale, 24 * scale, PAPER if not gray else DIM, a, 600, "mono")
    if strike > 0:
        line(c, x - w / 2 + 10, y, x - w / 2 + 10 + (w - 20) * strike, y, RED, 5, a)


def sc_dag(c, t):
    if t < t_twoad - 0.1:
        host_on_set(c, t, "host_explain", x=960, feet=1030, height=880)
        return
    digital_bg(c, t)
    flat = in_out(prog(t, t_sorts - 0.1, t_sorts + 0.9))
    endp = prog(t, ls("d04") - 0.3, ls("d04"))
    if endp < 1:
        a = 1 - endp
        # concurrent changes on two laptops
        for side, (g, oid) in enumerate([("alice", "x"), ("bob", "y")]):
            k = out_back(prog(t, t_twoad - 0.1 + side * 0.1, t_twoad + 0.25 + side * 0.1))
            if k > 0 and t < t_seen - 0.4:
                x = 560 + side * 800
                icon_laptop(c, x, 520, 260 * k, PAPER, clamp(k) * a)
                avatar(c, g, x, 340, 44 * k, t, alpha=clamp(k) * a)
                mk = out_back(prog(t, t_moment + side * 0.05, t_moment + 0.3 + side * 0.05))
                if mk > 0:
                    op_chip(c, t, x, 700, OPS[oid][0], g, clamp(mk) * a)
                if t > t_moment + 0.4:
                    text(c, "4:02:17 pm", x, 790, 24, DIM, a, 600, "mono")
        if t >= t_seen - 0.4:
            # the family tree: arrows point to what each author had seen
            tk = prog(t, t_seen - 0.4, t_tree + 0.4)
            pos = {}
            for i, oid in enumerate(ORDER):
                lbl, au, x, y, par = OPS[oid]
                fx, fy = 300 + i * 330, 540
                pos[oid] = (lerp(x, fx, flat), lerp(y, fy, flat))
            for i, oid in enumerate(ORDER):
                lbl, au, x, y, par = OPS[oid]
                ka = clamp(tk * len(ORDER) - i)
                for p_ in par:
                    (x0, y0), (x1, y1) = pos[p_], pos[oid]
                    line(c, x0 + 95, y0, lerp(x0 + 95, x1 - 105, ka), lerp(y0, y1, ka), LINE, 4, a * (1 - 0.6 * flat))
            for i, oid in enumerate(ORDER):
                lbl, au, x, y, par = OPS[oid]
                ka = clamp(tk * len(ORDER) - i + 0.5)
                op_chip(c, t, pos[oid][0], pos[oid][1], lbl, au, ka * a, scale=0.9)
                if flat > 0.5:
                    text(c, str(i + 1), pos[oid][0], pos[oid][1] - 60, 26, DIM, a * prog(flat, 0.5, 1), 700)
            if t < t_sorts:
                text(c, "each change points at what its author had seen", 960, 220, 30, DIM, prog(t, t_seen, t_seen + 0.3) * a, 600)
            else:
                text(c, "one order: parents first, ties broken the same way everywhere", 960, 220, 30, DIM, prog(t, t_sorts + 0.5, t_sorts + 0.8) * a, 600)
            # four laptops agree
            if t > t_same - 0.2:
                for j, g in enumerate(["alice", "bob", "ci", "robot"]):
                    k = out_back(prog(t, t_same - 0.2 + j * 0.1, t_same + 0.15 + j * 0.1))
                    x = 360 + j * 400
                    icon_laptop(c, x, 830, 150 * clamp(k), PAPER, clamp(k) * a)
                    avatar(c, g, x, 800, 26 * clamp(k), t, alpha=clamp(k) * a)
                    if t > t_everywhere + j * 0.1:
                        icon_check(c, x + 90, 770, 42, OK, a * prog(t, t_everywhere + j * 0.1, t_everywhere + 0.2 + j * 0.1))
                caption(c, "same changes in, same team out", t, t_same, le("d03") + 0.2, y=H - 30, size=32, accent=True)
        return
    # remove wins
    k = out_cubic(prog(t, ls("d04") - 0.2, ls("d04") + 0.2))
    op_chip(c, t, 960, 300, "add bob", "alice", k)
    rk = out_back(prog(t, t_removes - 0.1, t_removes + 0.25))
    mk = out_back(prog(t, t_removes + 0.1, t_removes + 0.45))
    line(c, 960, 334, 600, 470, LINE, 4, clamp(rk))
    line(c, 960, 334, 1320, 470, LINE, 4, clamp(mk))
    op_chip(c, t, 600, 500, "remove mallory", "alice", clamp(rk))
    wk = prog(t, t_wins - 0.1, t_wins + 0.4)
    op_chip(c, t, 1320, 500, "add mallory's friend", "thief", clamp(mk), gray=wk > 0.5, strike=wk)
    if wk > 0:
        text(c, "void", 1320, 600, 34, RED, wk, 800)
        text(c, "concurrent with her own removal → it never counts", 960, 760, 30, DIM, wk, 600)
    caption(c, "the removal wins", t, t_wins - 0.1, le("d04") + 0.5, y=H - 70, size=40, accent=True)


# ═════════════════════════════════════════════════════════════════ agent (Fri)
t_tests = wt("a01", "tests")
t_cap = wt("a02", "capability")
t_notsec = wt("a02", "secret")
t_use = wt("l24", "use")
t_placeholder = wt("l24", "placeholder")
t_b64 = wt("l24", "base64")
t_tricked = wt("l24", "tricked")
t_runout = wt("l25", "runs")
t_tier = wt("a03", "tier")
t_vote = wt("a03", "vote")
ev(t_tests, "type", 0.5, 0.4)
ev(t_cap, "card", 0.9, -0.3)
ev(t_notsec, "lock", 0.5, 0.5)
ev(t_use, "type", 0.6, 0.4)
ev(t_placeholder - 0.3, "scrub", 0.8, 0.4)
ev(t_tricked, "type", 0.6, 0.4)
ev(t_b64, "scrub", 0.8, 0.4)
ev(t_runout + 0.2, "expire", 0.9, -0.3)
for k in range(4):
    ev(t_tier - 0.3 + k * 0.1, "land", 0.5, -0.3 + k * 0.2)
ev(t_vote, "buzz_soft", 0.7, 0.3)
RAW_DB = "postgres://app:hunter2@db/app"


def scrubbed_line(c, t, x, y, prefix, raw, tag, t0, size=26):
    w = text(c, prefix, x, y, size, PAPER, 1, 500, "mono", "left")
    k = prog(t, t0, t0 + 0.45)
    if k < 1:
        n = int(len(raw) * (1 - k))
        text(c, raw[:n], x + w, y, size, AMBER, 1, 500, "mono", "left")
    if k > 0:
        tw = text_w(tag, size, 700, "mono") + 20
        a = out_back(k)
        rrect(c, x + w - 4, y - size * 0.95, tw * a, size * 1.35, 10, mix(PANEL, MAG, 0.2), clamp(k * 2), line=MAG, lw=2.5)
        text(c, tag, x + w + 6, y, size, MAG, clamp(k * 2), 700, "mono", "left")


def sc_agent(c, t):
    floor(c, t)
    if t >= t_tier - 0.4:
        # the tier ladder
        a = out_cubic(prog(t, t_tier - 0.4, t_tier))
        clay(c, "robot", "robot_puzzled" if t > t_vote else "robot_base", 300, FLOOR + 10, 400, t, shadow="digital")
        tiers = [("owner", "alice", PAPER), ("admin", "bob", GOLD), ("member", None, BLUE), ("agent", "robot", DIM)]
        for i, (nm, g, cc) in enumerate(tiers):
            k = out_back(prog(t, t_tier - 0.3 + i * 0.1, t_tier + 0.1 + i * 0.1))
            y = 200 + i * 160
            w = 900 - i * 90
            x = 960 - w / 2 + 120
            rrect(c, x, y - 60, w, 120, 22, mix(PANEL, cc, 0.12), clamp(k) * a, line=cc, lw=3)
            text(c, nm, x + 40, y + 12, 36, cc, clamp(k) * a, 700, align="left")
            if g:
                avatar(c, g, x + w - 200, y, 40, t, alpha=clamp(k) * a, ring=cc)
            vote = nm != "agent"
            vx = x + w - 80
            rrect(c, vx - 34, y - 26, 68, 52, 10, None, clamp(k) * a, line=cc, lw=3)
            text(c, "vote", vx, y + 8, 18, cc, clamp(k) * a, 700)
            if not vote:
                icon_cross(c, vx, y, 90, RED, clamp(k) * a, prog(t, t_vote - 0.05, t_vote + 0.25))
        return
    expired = t >= t_runout + 0.2
    rpose = "robot_puzzled" if (t_b64 - 0.3 <= t < t_b64 + 1.2) or expired else ("robot_work" if t > ls("a01") + 0.5 else "robot_base")
    clay(c, "robot", rpose, 380, FLOOR + 10, 420, t, shadow="digital")
    if t < t_cap - 0.2:
        ka = out_cubic(prog(t, ls("a01"), ls("a01") + 0.3))
        rrect(c, 760, 300, 900, 200, 24, PANEL, ka, line=LINE, lw=3)
        text(c, "task:  run the integration tests", 800, 380, 32, PAPER, ka, 600, "mono", "left")
        text(c, "needs:  DATABASE_URL", 800, 440, 30, MAG, ka * prog(t, t_tests, t_tests + 0.3), 600, "mono", "left")
    cp = out_back(prog(t, t_cap - 0.2, t_cap + 0.3))
    if cp > 0:
        fall = in_cubic(prog(t, t_runout + 0.2, t_runout + 1.0))
        cx, cy = 600, 300 + fall * 500
        c.save()
        c.translate(cx, cy)
        c.rotate(fall * 25)
        c.scale(clamp(cp), clamp(cp))
        cc = mix(GOLD, CIPHER, prog(t, t_runout + 0.2, t_runout + 0.4))
        a_ = 1 - prog(fall, 0.6, 1)
        rrect(c, -190, -120, 380, 240, 22, mix(PANEL, cc, 0.18), a_, line=cc, lw=3)
        text(c, "grant g-b8b4", -160, -70, 24, cc, a_, 700, align="left")
        text(c, "use: DATABASE_URL", -160, -22, 24, PAPER, a_, 600, "mono", "left")
        text(c, "see: never", -160, 16, 24, PAPER, a_, 600, "mono", "left")
        rem = 1 - prog(t, t_cap + 0.3, t_runout + 0.2)
        pth = skia.Path()
        pth.addArc(skia.Rect.MakeXYWH(90, -10, 70, 70), -90, 360 * rem)
        c.drawPath(pth, stroke(cc, 7, a_))
        text(c, "15:00" if rem > 0.99 else f"{int(rem * 15):02d}:{int((rem * 900) % 60):02d}", -160, 64, 22, DIM, a_, 500, "mono", "left")
        c.restore()
        if expired:
            text(c, "grant expired", 600, 300, 34, RED, prog(t, t_runout + 0.4, t_runout + 0.7), 700)
    sa = out_cubic(prog(t, t_notsec - 0.2, t_notsec + 0.2)) * (1 - prog(t, t_use - 0.2, t_use + 0.2))
    if sa > 0:
        rrect(c, 1100, 380, 560, 220, 30, PANEL, sa, line=LINE, lw=3)
        token(c, 1380, 490, "DATABASE_URL", MAG, sa, scale=0.8)
        icon_lock(c, 1600, 420, 50, PAPER, sa)
        text(c, "the secret itself stays with tint", 1380, 650, 26, DIM, sa, 500)
    if t >= t_use - 0.2:
        x, y, w, h = 860, 110, 980, 600
        panel(c, x, y, w, h, "agent's terminal (scrubbed)", out_cubic(prog(t, t_use - 0.2, t_use + 0.1)))
        text(c, "$ " + typed("tint run --grant g-b8b4 -- pnpm test", t, t_use, 40), x + 40, y + 100, 26, PAPER, 1, 500, "mono", "left")
        if t > t_use + 1.0:
            scrubbed_line(c, t, x + 40, y + 160, "connecting to ", RAW_DB, "‹DATABASE_URL›", t_placeholder - 0.4)
        if t > t_placeholder + 0.4:
            text(c, "tests: 14 passed", x + 40, y + 220, 26, OK, 1, 500, "mono", "left")
        if t > t_tricked:
            text(c, "$ " + typed("printf $DATABASE_URL | base64", t, t_tricked, 34), x + 40, y + 300, 26, PAPER, 1, 500, "mono", "left")
        if t > t_b64 - 0.5:
            scrubbed_line(c, t, x + 40, y + 360, "", "cG9zdGdyZXM6Ly9hcHA6aHVudGVyMkBkYi9hcHA=", "‹DATABASE_URL:base64›", t_b64 - 0.1)
        if t > ls("l25"):
            ex = prog(t, t_runout + 0.2, t_runout + 0.4)
            if ex > 0:
                text(c, "$ tint run --grant g-b8b4 -- pnpm test", x + 40, y + 440, 26, PAPER, 1, 500, "mono", "left")
                text(c, "✗ grant g-b8b4 expired", x + 40, y + 500, 26, RED, ex, 600, "mono", "left")
    caption(c, "a capability, not a secret", t, t_cap, le("a02") + 0.3, y=H - 50, size=36, accent=True)


# ═════════════════════════════════════════════════════════════════ offboard (three months later)
t_moves = wt("o01", "moves")
t_rm_dev = wt("o01", "dev")
t_rm_prod = wt("o01", "prod")
t_any = wt("o02", "any")
t_syncs = wt("o02", "syncs")
t_holds = wt("o02", "holds")
t_fresh = wt("o02", "fresh")
t_remain = wt("o02", "remain")
t_refuse = wt("o03", "refuses")
t_gitrepo = wt("o03", "git")
t_gets = wt("o03", "gets")
t_gray = wt("o03", "gray")
t_revoke = wt("o03", "revoke")
t_still = t_gets
t_honest = wt("o04", "but")
t_l28 = ls("l28")
t_rotate = wt("l28", "rotate")
t_nag = wt("l28", "nagging")
ev(t_moves, "steps", 0.6, 0.4)
ev(t_rm_dev, "pop", 0.6, -0.2)
ev(t_rm_prod, "pop", 0.6, -0.2)
ev(t_syncs, "blip", 0.6, -0.4)
ev(t_holds, "alarm", 0.6, 0)
ev(t_fresh, "rekey", 0.9)
for k in range(3):
    ev(t_remain + k * 0.15, "key", 0.4, -0.4 + k * 0.4)
ev(t_refuse, "buzz_soft", 0.7, 0.4)
ev(t_gitrepo, "pop", 0.5, 0.6)
for k in range(4):
    ev(t_gets + k * 0.3, "blip", 0.35, 0.6)
ev(t_gray, "thud", 0.6, 0.6)
ev(t_revoke, "strike", 0.8, 0.6)
ev(t_honest, "cut", 0.3)
ev(t_l28, "whoosh", 0.4)
ev(wt("l28", "exactly"), "pop", 0.6)
ev(t_nag, "bell", 0.8, 0.4)
ev(t_rotate, "ding", 0.8, -0.2)
MESH2 = {"alice": (380, 640), "ci": (960, 760), "bob": (1560, 640)}


def rotation_list(c, t):
    x, y, w, h = 460, 220, 1000, 520
    a = out_cubic(prog(t, t_l28, t_l28 + 0.3))
    panel(c, x, y, w, h, None, a)
    avatar(c, "bob", x + 80, y + 80, 44, t, alpha=a, gray=True)
    text(c, "Bob could read these, and they're still live:", x + 150, y + 92, 32, PAPER, a, 600, align="left")
    rows = [("STRIPE_KEY", "sk_live_51Hx…", "sk_live_9QaZ…"), ("DATABASE_URL", "postgres://…", None), ("OPENAI_API_KEY", "sk-proj-…", None)]
    for i, (k_, old, new) in enumerate(rows):
        yy = y + 200 + i * 105
        hl = prog(t, t_l28 + 0.35 + i * 0.2, t_l28 + 0.65 + i * 0.2)
        rot = prog(t, t_rotate, t_rotate + 0.35) if new else 0
        rrect(c, x + 50, yy - 52, w - 100, 84, 16, mix(PANEL, mix(AMBER, OK, rot), 0.12), a * hl, line=mix(AMBER, OK, rot), lw=2.5)
        text(c, k_, x + 90, yy + 4, 28, PAPER, a * hl, 700, "mono", "left")
        text(c, new if rot > 0.5 else old, x + 450, yy + 4, 26, DIM, a * hl, 500, "mono", "left")
        if rot > 0.5:
            icon_check(c, x + w - 210, yy - 6, 40, OK, a)
            text(c, "rotated", x + w - 90, yy + 4, 28, OK, a, 700, align="right")
        else:
            nag = math.sin((t - t_nag) * 30) * 8 * (1 - prog(t, t_nag, t_nag + 0.6)) if t > t_nag else 0
            c.save()
            c.translate(x + w - 220, yy - 8)
            c.rotate(nag)
            icon_warn(c, 0, 0, 44, AMBER, a * hl)
            c.restore()
            text(c, "rotate", x + w - 90, yy + 4, 28, AMBER, a * hl, 700, align="right")


def sc_offboard(c, t):
    if t_honest - 0.1 <= t < t_l28:
        host_on_set(c, t, "host_shrug", x=960, feet=1030, height=880)
        return
    if t >= t_l28:
        digital_bg(c, t)
        rotation_list(c, t)
        return
    floor(c, t)
    if t < ls("o02") - 0.1:
        # Bob packs up; Alice removes him from both groups
        left = prog(q(t), t_moves, t_moves + 2.2)
        clay(c, "bob", "bob2_leave", lerp(BOB_X, W + 300, in_cubic(left)), FLOOR + 10 - abs(math.sin(q(t) * math.pi * 4)) * 8 * (left > 0), 470, t,
             shadow="digital")
        clay(c, "alice", "alice2_type", ALICE_X, FLOOR + 10, 440, t, shadow="digital")
        term(c, t, 560, 90, 760, [(t_rm_dev - 0.3, "tint group remove dev bob", "cmd", None), (t_rm_prod - 0.3, "tint group remove prod bob", "cmd", None)],
             size=24, gap=46, h=210)
        gd = prog(t, t_rm_dev + 0.3, t_rm_dev + 0.7)
        gp = prog(t, t_rm_prod + 0.3, t_rm_prod + 0.7)
        group_slab(c, t, 560, 360, 760, "dev", MAG, ["alice", "bob"], 1, h=130, gone={"bob": gd})
        group_slab(c, t, 560, 530, 760, "prod", AMBER, ["alice", "bob", "ci"], 1, h=130, gone={"bob": gp})
        return
    # self-healing: some teammate's laptop notices, rekeys for who remains
    mesh(c, t, MESH2, 0.8)
    for g, (x, y) in MESH2.items():
        if g == "bob":
            node(c, t, g, x, y, h=200, pose="bob2_base", gray=True, label=False, dim=0.6)
            text(c, "Bob (removed)", x, y + 64, 26, DIM, 1, 600)
        else:
            node(c, t, g, x, y, h=200, pose="alice2_base" if g == "alice" else None)
    sk = prog(t, t_syncs - 0.1, t_syncs + 0.5)
    if 0 < sk < 1:
        x, y = MESH2["ci"]
        circle(c, x, y - 90, 60 + 160 * sk, None, 1 - sk, line=OK, lw=5)
    hk = out_back(prog(t, t_holds - 0.1, t_holds + 0.25)) * (1 - prog(t, t_fresh, t_fresh + 0.3))
    if hk > 0:
        chip(c, 960, 220, "⚠  bob still holds  dev · epoch 7", RED, clamp(hk), 26)
    fk = prog(t, t_fresh, t_fresh + 0.4)
    if fk > 0:
        x, y = 960, 220
        w = 520
        rrect(c, x - w / 2, y - 50, w, 100, 50, mix(PANEL, MAG, 0.18), 1, line=MAG, lw=3)
        icon_lock(c, x - w / 2 + 58, y + 2, 44, MAG, 1)
        sy = 1 - abs(fk * 2 - 1)
        label = "dev · epoch 8" if fk >= 0.5 else "dev · epoch 7"
        c.save()
        c.translate(x + 30, y)
        c.scale(1, max(0.05, 1 - sy))
        text(c, label, 0, 13, 36, PAPER, 1, 700)
        c.restore()
        for j, g in enumerate(["alice", "ci"]):
            k = prog(t, t_remain + j * 0.15, t_remain + 0.7 + j * 0.15)
            if 0 < k < 1:
                gx, gy = MESH2[g]
                icon_key(c, lerp(x, gx, in_out(k)), lerp(y + 60, gy - 140, in_out(k)), 46, GOLD, 1)
        if t > t_remain + 0.6:
            text(c, "new key, wrapped only to who remains", x, y + 90, 24, DIM, prog(t, t_remain + 0.6, t_remain + 0.9), 500)
    if t >= ls("o03") - 0.1:
        bx, by = MESH2["bob"]
        # peers refuse him: the p2p links to Bob are cut
        rk = prog(t, t_refuse - 0.05, t_refuse + 0.3)
        for g in ("alice", "ci"):
            gx, gy = MESH2[g]
            f = 0.78 if g == "alice" else 0.5
            mx, my = gx + (bx - gx) * f, gy + (by - gy) * f - 40
            icon_cross(c, mx, my, 60, RED, clamp(rk * 2), rk)
        if rk > 0:
            text(c, "peers refuse to sync", 1240, by + 110, 24, RED, rk, 700)
        # …but the git remote still serves anyone who can read the repo
        sx, sy = 1560, 270
        ga = out_back(prog(t, t_gitrepo - 0.1, t_gitrepo + 0.25))
        if ga > 0:
            rrect(c, sx - 120, sy - 70, 240, 140, 20, mix(PANEL, PAPER, 0.06), clamp(ga), line=PAPER, lw=2.5)
            icon_server(c, sx - 60, sy, 56, PAPER, clamp(ga))
            text(c, "git repo", sx + 40, sy + 8, 26, PAPER, clamp(ga), 700)
        cut = prog(t, t_revoke - 0.05, t_revoke + 0.3)
        for k_ in range(6):
            k = prog(t, t_gets + k_ * 0.3, t_gets + 0.8 + k_ * 0.3)
            if 0 < k < 1 and t < t_revoke:
                kk = in_out(k)
                sealed_box(c, sx, lerp(sy + 70, by - 120, kk), 38, MAG, readable=0.0, t=t)
        n = min(6, int(max(0, min(t, t_revoke) - t_gets) / 0.3))
        for k_ in range(n):
            sealed_box(c, bx - 170 - (k_ % 3) * 46, by - 170 + (k_ // 3) * 46, 40, MAG, readable=0.0, t=t)
        gk = prog(t, t_gray - 0.1, t_gray + 0.3)
        if gk > 0:
            text(c, "they stay gray", bx - 216, by - 220, 26, DIM, gk, 700)
        if cut > 0:
            line(c, sx, sy + 70, sx, sy + 130, RED, 5, 0.8 * cut, dash=[10, 8])
            icon_cross(c, sx, sy + 100, 54, RED, cut, cut)
            chip(c, sx - 60, sy - 120, "revoke his repo access too", RED, cut, 24)


# ═════════════════════════════════════════════════════════════════ close
t_vault = wt("l29", "vault")
t_server2 = wt("l29", "server")
t_jj = wt("l29", "jj")
t_c01 = ls("c01")
t_proto = wt("c01", "prototype")
t_yet = wt("c01", "yet")
t_open = wt("c02", "open")
t_forked = wt("c02", "forked")
t_apart = wt("c02", "apart")
t_needs = wt("c02", "needs")
t_l30 = ls("l30")
t_l31 = ls("l31")
CHORD = MARKS["chord68"]
END = CHORD + 3.6
ev(t_vault, "pop", 0.6, -0.4)
ev(t_vault + 0.25, "strike", 0.6, -0.4)
ev(t_server2, "pop", 0.6, 0.4)
ev(t_server2 + 0.25, "strike", 0.6, 0.4)
ev(t_jj, "type", 0.7)
ev(t_c01, "cut", 0.4)
ev(t_proto, "stamp", 0.9)
ev(t_forked, "zip", 0.6)
for k in range(4):
    ev(t_apart + 0.2 + k * 0.12, "pop", 0.45, -0.6 + k * 0.4)
ev(t_l30, "cut", 0.4)
ev(t_l31, "shimmer", 0.6)
ev(CHORD, "reveal", 0.7)


def sc_close(c, t):
    if t < t_c01 - 0.1:
        digital_bg(c, t)
        for i, (ti, ic, lbl) in enumerate([(t_vault, icon_vault, "no vault"), (t_server2, icon_server, "no server")]):
            a = out_back(prog(t, ti - 0.1, ti + 0.25))
            if a > 0:
                x = 600 + i * 720
                ic(c, x, 320, 150 * a, PAPER, clamp(a))
                icon_cross(c, x, 320, 190, RED, clamp(a), prog(t, ti + 0.2, ti + 0.45))
                text(c, lbl, x, 480, 34, DIM, clamp(a), 600)
        ja = out_cubic(prog(t, t_jj - 0.4, t_jj))
        if ja > 0:
            x, y, w, h = 460, 600, 1000, 300
            panel(c, x, y, w, h, "~/my-project", ja)
            text(c, "$ " + typed("jj secrets run -- cargo test", t, t_jj - 0.1, 30), x + 40, y + 110, 32, PAPER, ja, 500, "mono", "left")
            if t > t_jj + 1.1:
                text(c, "✓ secrets injected · 0 written to disk", x + 40, y + 180, 28, OK, prog(t, t_jj + 1.1, t_jj + 1.4), 500, "mono", "left")
                text(c, "jj never snapshots secret paths", x + 40, y + 236, 24, DIM, prog(t, t_jj + 1.4, t_jj + 1.7), 500, "mono", "left")
        return
    if t < t_l30 - 0.1:
        digital_bg(c, t)
        # the repo card, stamped; then it forks
        fk = in_out(prog(t, t_forked - 0.1, t_forked + 0.8))
        rx = lerp(960, 420, fk)
        rrect(c, rx - 260, 300, 520, 220, 26, PANEL, 1, line=LINE, lw=3)
        text(c, "iSparsh/tint", rx, 380, 40, PAPER, 1, 700, "mono")
        text(c, "open source · Rust", rx, 430, 24, DIM, 1, 500)
        text(c, "github.com/iSparsh/tint", rx, 475, 22, BLUE, prog(t, t_open, t_open + 0.3), 600, "mono")
        sp = prog(t, t_proto - 0.12, t_proto)
        if sp > 0:
            sc = lerp(2.4, 1.0, in_cubic(sp)) * (1 - 0.25 * fk)
            c.save()
            c.translate(rx, lerp(600, 590, fk))
            c.rotate(-5)
            c.scale(sc, sc)
            a2 = clamp(sp * 2)
            w = text_w("RESEARCH PROTOTYPE", 56, 800) + 60
            rrect(c, -w / 2, -52, w, 92, 16, AMBER, 0.16 * a2, line=AMBER, lw=7, lalpha=a2)
            text(c, "RESEARCH PROTOTYPE", 0, 20, 56, AMBER, a2, 800)
            c.restore()
        if t > t_yet - 0.2 and fk < 0.5:
            text(c, "not for production secrets (yet)", 960, 730, 34, PAPER, prog(t, t_yet - 0.2, t_yet + 0.1) * (1 - fk * 2), 600)
        if fk > 0:
            labels = ["+ your KMS", "+ your policy engine", "+ your audit pipeline", "+ whatever you need"]
            for i, lbl in enumerate(labels):
                k = out_back(prog(t, t_apart + 0.2 + i * 0.12, t_apart + 0.5 + i * 0.12))
                y = 230 + i * 150
                pth = skia.Path()
                pth.moveTo(rx + 260, 410)
                pth.cubicTo(rx + 420, 410, 900, y, 1040, y)
                pp = stroke(BLUE, 5, fk)
                pp.setPathEffect(skia.DashPathEffect.Make([2000 * fk, 4000], 0))
                c.drawPath(pth, pp)
                if k > 0:
                    rrect(c, 1040, y - 46, 640, 92, 20, mix(PANEL, BLUE, 0.14), clamp(k), line=BLUE, lw=3)
                    text(c, "your-team/tint", 1080, y - 6, 26, PAPER, clamp(k), 700, "mono", "left")
                    text(c, lbl, 1080, y + 28, 22, BLUE, clamp(k), 600, align="left")
        caption(c, "fork it · build the version your team needs", t, t_needs - 0.6, le("c02") + 0.3, y=H - 70, size=36, accent=True)
        return
    if t < CHORD:
        if t < t_l31:
            host_on_set(c, t, "host_explain", x=900, feet=1030, height=860)
            return
        hx, feet, hh = 620, 1015, 820
        host_on_set(c, t, "host_hold", x=hx, feet=feet, height=hh)
        cx, cy, cw, ch = host_card_rect(hx, feet, hh)
        k = int(t * CLAY_FPS)
        jx = (hash01("host", 0, k, "x") - 0.5) * 2.2
        text(c, ".env", cx + cw / 2 + jx, cy + ch * 0.64, ch * 0.42, (40, 44, 56), 0.92, 700, "mono")
        px, py, pw, ph = 980, 240, 800, 440
        a = out_cubic(prog(t, t_l31, t_l31 + 0.35))
        panel(c, px, py, pw, ph, ".env", a)
        readers = [["alice", "bob"], ["alice", "ci"], ["alice", "robot"]]
        layer_c = [MAG, AMBER, MAG]
        for i, (k_, v_, _) in enumerate(ENV_LINES):
            yy = py + 130 + i * 100
            sh = out_cubic(prog(t, t_l31 + 0.3 + i * 0.25, t_l31 + 0.8 + i * 0.25))
            rrect(c, px + 30, yy - 50, pw - 60, 76, 38, layer_c[i], 0.16 * sh * a, line=layer_c[i], lw=3, lalpha=sh * a)
            text(c, k_, px + 70, yy, 28, layer_c[i], a, 700, "mono", "left")
            for j, g in enumerate(readers[i]):
                avatar(c, g, px + pw - 80 - j * 62, yy - 12, 26 * sh, t, ring=layer_c[i], alpha=sh * a, seed=j)
        return
    digital_bg(c, t)
    tp = t - CHORD
    word = "tint"
    size = 230
    tw = text_w(word, size, 800)
    x = W / 2 - tw / 2
    cols_ = [BLUE, MAG, AMBER, PAPER]
    for i, ch in enumerate(word):
        a = clamp(prog(tp, i * 0.05, 0.15 + i * 0.05) * 1.5)
        r = smooth(prog(tp, 0.1 + i * 0.07, 0.4 + i * 0.07))
        text(c, ch, x, 500, size, mix(CIPHER, cols_[i], r), a, 800, align="left")
        x += text_w(ch, size, 800)
    text(c, "secrets that know who they belong to", W / 2, 620, 40, PAPER, prog(tp, 0.5, 0.9), 500)
    text(c, "github.com/iSparsh/tint", W / 2, 700, 30, BLUE, prog(tp, 0.8, 1.2), 600, "mono")
    text(c, "a research prototype · iroh · jj · CNSA 2.0 via AWS-LC", W / 2, 760, 24, DIM, prog(tp, 1.0, 1.4), 500)


# ═════════════════════════════════════════════════════════════════ edit
def after(lid, pad=0.12):
    return le(lid) + pad


SCENES = [
    ("open", 0.0, sc_open),
    ("places", ls("l05") - 0.25, sc_places),
    ("flip", ls("l08") - 0.2, sc_flip),
    ("layers", ls("l10") - 0.3, sc_layers),
    ("share", ls("l13") - 0.3, sc_share),
    ("pq", ls("p17") - 0.3, sc_pq),
    ("recap", ls("r01") - 0.3, sc_recap),
    ("team", after("r02"), sc_team),
    ("setup", ls("s01") - 0.3, sc_setup),
    ("join", after("s04"), sc_join),
    ("work", ls("l21") - 0.3, sc_work),
    ("mailbox", after("l22"), sc_mailbox),
    ("prod", after("m04"), sc_prod),
    ("dag", ls("d01") - 0.3, sc_dag),
    ("agent", after("d04"), sc_agent),
    ("offboard", after("a03"), sc_offboard),
    ("close", ls("l29") - 0.3, sc_close),
]
FIRST = {"team": "w01", "join": "j01", "mailbox": "m01", "prod": "q01", "agent": "a01", "offboard": "o01"}
CARDS = {"team": ("ONE WEEK", "Meet the team", PAPER), "join": ("TUESDAY", "Bob joins", MAG), "mailbox": ("WEDNESDAY", "Nobody's online", BLUE),
         "prod": ("THURSDAY", "Production", AMBER), "agent": ("FRIDAY", "The agent", BLUE), "offboard": ("THREE MONTHS LATER", "Bob moves on", RED)}
DAYS = {"setup": 0, "join": 1, "work": 1, "mailbox": 2, "prod": 3, "agent": 4}
SWEEP = {"layers": BLUE, "share": MAG, "pq": GOLD, "places": MAG, "setup": MAG, "work": MAG, "close": BLUE}
SWEEP_DUR = 0.42
for name, t0, _ in SCENES[1:]:
    if name in CARDS:
        ev(t0, "reveal", 0.6)
        ev(ls(FIRST[name]) - 0.35, "sweep", 0.45)
    else:
        ev(t0, "sweep" if name in SWEEP else "cut", 0.5)


def scene_at(t):
    cur = 0
    for i, (_, t0, _) in enumerate(SCENES):
        if t >= t0:
            cur = i
    return cur


def day_strip(c, t, day, a):
    for i, d in enumerate("MTWTF"):
        on = i == day
        x = 70 + i * 46
        rrect(c, x - 18, 40, 36, 40, 9, PAPER if on else PANEL, a * (1 if on else 0.75), line=LINE if not on else None, lw=2)
        text(c, d, x, 68, 20, INK if on else DIM, a, 800)
    text(c, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"][day], 70 + 5 * 46 + 6, 68, 22, PAPER, a, 600, align="left")


def card(c, t, t0, t1, kicker, title, color):
    """Chapter card: kicker + title; letters go from ciphertext gray to color; wipes up into the scene."""
    out = in_out(prog(t, t1 - 0.32, t1))
    c.save()
    c.clipRect(skia.Rect.MakeXYWH(0, 0, W, H * (1 - out)))
    digital_bg(c, t)
    tp = t - t0
    text(c, kicker, W / 2, 440, 30, color, out_cubic(prog(tp, 0.0, 0.3)), 700, track=8)
    size = 120
    tw_ = text_w(title, size, 800)
    x = W / 2 - tw_ / 2
    for i, ch in enumerate(title):
        a = clamp(prog(tp, 0.05 + i * 0.015, 0.2 + i * 0.015) * 1.4)
        r = smooth(prog(tp, 0.25 + i * 0.02, 0.6 + i * 0.02))
        text(c, ch, x, 590, size, mix(CIPHER, color, r), a, 800, align="left")
        x += text_w(ch, size, 800)
    line(c, W / 2 - 60, 650, W / 2 + 60, 650, color, 4, out_cubic(prog(tp, 0.3, 0.6)))
    c.restore()
    if out > 0:
        line(c, 0, H * (1 - out), W, H * (1 - out), color, 6, 0.9 * (1 - out))


def frame(c, t):
    i = scene_at(t)
    name, t0, fn = SCENES[i]
    if i > 0 and name in SWEEP and t < t0 + SWEEP_DUR:
        k = in_out((t - t0) / SWEEP_DUR)
        edge = lerp(-300, W + 300, k)
        fn(c, t)
        c.save()
        pth = skia.Path()
        pth.moveTo(edge + 180, 0)
        pth.lineTo(W + 400, 0)
        pth.lineTo(W + 400, H)
        pth.lineTo(edge - 180, H)
        pth.close()
        c.clipPath(pth, skia.ClipOp.kIntersect, True)
        SCENES[i - 1][2](c, t)
        c.restore()
        band = skia.Path()
        band.moveTo(edge + 120, 0)
        band.lineTo(edge + 200, 0)
        band.lineTo(edge - 160, H)
        band.lineTo(edge - 240, H)
        band.close()
        c.drawPath(band, fill(SWEEP[name], 0.95))
    else:
        fn(c, t)
    if name in DAYS:
        day_strip(c, t, DAYS[name], 0.95)
    if name in CARDS:
        t1 = ls(FIRST[name]) - 0.1
        if t < t1:
            card(c, t, t0, t1, *CARDS[name])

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
t_last = wt("l17", "last")
t_xw = wt("l17", "X-Wing")
t_classic = wt("l17", "classic")
t_pq = wt("l17", "post-quantum")
t_braid = wt("l17", "braided")
t_record = wt("l18", "record")
t_tomorrow = wt("l18", "tomorrow")
ev(ls("l17"), "whoosh", 0.4)
ev(t_last, "lock", 0.8)
ev(t_classic, "pop", 0.6, -0.5)
ev(t_pq, "pop", 0.6, 0.5)
ev(t_braid - 0.1, "twist", 0.8)
ev(t_record, "rec", 0.6, -0.5)
ev(wt("l18", "quantum"), "zap", 0.7, 0.5)
ev(t_tomorrow + 0.25, "deflect", 0.9, 0.3)


def sc_pq(c, t):
    digital_bg(c, t)
    t0 = ls("l17")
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
        caption(c, "copies end up everywhere", t, wt("l17", "everywhere") - 0.2, t_last, y=H - 70, size=36, accent=True)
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
        text(c, "X25519", ox, oy + 230, 34, BLUE, ca, 700, "mono")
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
        text(c, "ML-KEM-768", ox, oy + 230, 34, MAG, pa, 700, "mono")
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
        text(c, "X-Wing", cx, cy + 230, 48, GOLD, out_cubic(prog(t, t_xw, t_xw + 0.3)), 800)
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


# ═════════════════════════════════════════════════════════════════ S6 onboarding + leak guard
t_bob = wt("l19", "Bob")
t_sync = wt("l19", "sync")
t_appr = wt("l20", "approves")
t_lights = wt("l20", "lights")
t_runs = wt("l21", "runs")
t_disk = wt("l21", "disk")
t_paste = wt("l22", "pastes")
t_refused = wt("l22", "Refused")
t_exact = wt("l22", "exact")
ev(t_bob, "steps", 0.6, 0.5)
ev(t_sync, "whoosh", 0.6, -0.2)
ev(t_appr, "chime", 0.9, -0.4)
ev(t_appr + 0.4, "key", 0.6, 0.3)
ev(t_lights, "sparkle", 1.0, 0.4)
ev(t_runs, "type", 0.6, 0.3)
ev(wt("l21", "flow"), "zip", 0.6, 0.3)
ev(t_disk, "thud", 0.5, 0.3)
ev(t_paste - 0.2, "type", 0.7, 0.3)
ev(t_refused, "buzz", 1.0, 0.2)
ev(t_exact, "ding", 0.7, 0.2)
BOB_X, ALICE_X, FLOOR = 1640, 380, 960


def bob_panel(c, t, a=1.0):
    x, y, w, h = 860, 110, 820, 330
    panel(c, x, y, w, h, "bob's laptop", a)
    lit = smooth(prog(t, t_lights, t_lights + 0.5))
    for i, (kind, label) in enumerate([("code", "code"), ("dev", "dev"), ("prod", "prod")]):
        rd = {"code": 1.0, "dev": lit, "prod": 0.0}[kind]
        if t < t_appr and kind == "code":
            rd = 1.0
        sealed_box(c, x + 160 + i * 250, y + 175, 120, KIND_COL[kind], readable=rd, a=a, t=t)
        text(c, label, x + 160 + i * 250, y + 290, 24, DIM if rd < 0.5 else KIND_COL[kind], a, 600)
    if lit > 0 and lit < 1:
        for k in range(10):
            ang = k / 10 * math.tau
            r = 80 + 120 * lit
            circle(c, x + 410 + math.cos(ang) * r, y + 175 + math.sin(ang) * r * 0.7, 5 * (1 - lit), MAG, 1 - lit)


def sc_onboard(c, t):
    digital_bg(c, t)
    c.drawRect(skia.Rect.MakeXYWH(0, FLOOR, W, H - FLOOR), fill(INK2, 0.9))
    line(c, 0, FLOOR, W, FLOOR, LINE, 3)
    # Alice (always there), Bob walks in on his name
    apose = "alice2_approve" if t_appr <= t < t_appr + 2.6 else "alice2_base"
    clay(c, "alice", apose, ALICE_X, FLOOR + 10, 430, t, shadow="digital")
    # join request travels Bob → Alice
    jp = prog(t, t_sync, t_sync + 0.9)
    if 0 < jp < 1.4 and t < t_appr + 0.2:
        k = in_out(min(jp, 1))
        x = lerp(BOB_X - 160, ALICE_X + 180, k)
        y = 560 - math.sin(k * math.pi) * 120
        w = text_w("join request · bob", 22, 600, "mono") + 30
        rrect(c, x - w / 2, y - 22, w, 44, 22, PANEL, 1, line=PAPER, lw=2)
        text(c, "join request · bob", x, y + 8, 22, PAPER, 1, 600, "mono")
    # approval: check + a key flies to Bob
    ap = pop(t, t_appr)
    if ap > 0 and t < t_runs:
        circle(c, ALICE_X + 40, 380, 46 * ap, OK, 0.22 * clamp(ap))
        icon_check(c, ALICE_X + 40, 380, 60 * ap, OK, clamp(ap))
        kp = prog(t, t_appr + 0.35, t_appr + 1.2)
        if 0 < kp < 1:
            k = in_out(kp)
            icon_key(c, lerp(ALICE_X + 40, BOB_X - 60, k), lerp(380, 520, k) - math.sin(k * math.pi) * 160, 60, GOLD, 1)
        if t > t_appr + 0.3:
            text(c, "epoch keys wrapped to bob (X-Wing)", ALICE_X + 40, 460, 22, DIM, prog(t, t_appr + 0.3, t_appr + 0.6), 500)
    # Bob's laptop → terminal → editor
    if t < t_runs:
        bob_panel(c, t, out_cubic(prog(t, t_bob + 0.3, t_bob + 0.7)))
    elif t < t_paste - 0.3:
        x, y, w, h = 720, 110, 920, 440
        panel(c, x, y, w, h, "bob@laptop", 1)
        text(c, "$ " + typed("tint run -- pnpm dev", t, t_runs, 30), x + 40, y + 100, 30, PAPER, 1, 500, "mono", "left")
        # dev layer → process, never to disk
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
        x, y, w, h = 600, 110, 980, 500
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
            # exact match against a value Bob can read
            tx, ty = 660, 740
            rrect(c, tx - 40, ty - 50, 760, 90, 18, mix(PANEL, MAG, 0.15), ex, line=MAG, lw=3)
            text(c, "dev:  STRIPE_KEY = sk_live_51HxQ2aliceRealKey", tx, ty + 6, 24, PAPER, ex, 600, "mono", "left")
            line(c, x + 400, y + 290, tx + 300, ty - 50, MAG, 4, ex, dash=[10, 8])
            text(c, "exact match", tx + 520, ty - 70, 26, MAG, ex, 700)
    walk = prog(q(t), t_bob - 0.1, t_bob + 0.9)
    bx = lerp(W + 250, BOB_X, out_cubic(walk))
    bob_y = FLOOR + 10 - abs(math.sin(q(t) * math.pi * 4)) * 10 * (0 < walk < 1)
    if t < t_appr:
        bpose = "bob2_wave"
    elif t < t_paste:
        bpose = "bob2_joy" if t_lights <= t < t_lights + 2.2 else "bob2_base"
    else:
        bpose = "bob2_oops" if t < t_exact + 1.0 else "bob2_base"
    clay(c, "bob", bpose, bx, bob_y, 470, t, shadow="digital")


# ═════════════════════════════════════════════════════════════════ S7 agents
t_cap = wt("l23", "capability")
t_notsec = wt("l23", "secret")
t_use = wt("l24", "use")
t_placeholder = wt("l24", "placeholder")
t_b64 = wt("l24", "base64")
t_tricked = wt("l24", "tricked")
t_runout = wt("l25", "runs")
ev(ls("l23"), "whoosh", 0.4)
ev(t_cap, "card", 0.9, -0.3)
ev(t_notsec, "lock", 0.5, 0.5)
ev(t_use, "type", 0.6, 0.4)
ev(t_placeholder - 0.3, "scrub", 0.8, 0.4)
ev(t_tricked, "type", 0.6, 0.4)
ev(t_b64, "scrub", 0.8, 0.4)
ev(t_runout + 0.2, "expire", 0.9, -0.3)

RAW_DB = "postgres://app:hunter2@db/app"


def scrubbed_line(c, t, x, y, prefix, raw, tag, t0, size=26):
    """Raw value appears, then is replaced in place by the placeholder (what the model's context sees)."""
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
    digital_bg(c, t)
    c.drawRect(skia.Rect.MakeXYWH(0, FLOOR, W, H - FLOOR), fill(INK2, 0.9))
    line(c, 0, FLOOR, W, FLOOR, LINE, 3)
    expired = t >= t_runout + 0.2
    rpose = "robot_puzzled" if (t_b64 - 0.3 <= t < t_b64 + 1.2) or expired else "robot_work"
    clay(c, "robot", rpose, 380, FLOOR + 10, 420, t, shadow="digital")
    # capability card
    cp = out_back(prog(t, t_cap - 0.2, t_cap + 0.3))
    if cp > 0:
        fall = in_cubic(prog(t, t_runout + 0.2, t_runout + 1.0))
        cx, cy = 600, 300 + fall * 500
        c.save()
        c.translate(cx, cy)
        c.rotate(fall * 25)
        c.scale(clamp(cp), clamp(cp))
        cc = mix(GOLD, CIPHER, prog(t, t_runout + 0.2, t_runout + 0.4))
        rrect(c, -190, -120, 380, 240, 22, mix(PANEL, cc, 0.18), 1 - prog(fall, 0.6, 1), line=cc, lw=3)
        a_ = 1 - prog(fall, 0.6, 1)
        text(c, "capability", -160, -70, 24, cc, a_, 700, align="left")
        text(c, "use: DATABASE_URL", -160, -22, 24, PAPER, a_, 600, "mono", "left")
        text(c, "see: never", -160, 16, 24, PAPER, a_, 600, "mono", "left")
        # timer ring
        rem = 1 - prog(t, t_cap + 0.3, t_runout + 0.2)
        pth = skia.Path()
        pth.addArc(skia.Rect.MakeXYWH(90, -10, 70, 70), -90, 360 * rem)
        c.drawPath(pth, stroke(cc, 7, a_))
        text(c, "15:00" if rem > 0.99 else f"{int(rem * 15):02d}:{int((rem * 900) % 60):02d}", -160, 64, 22, DIM, a_, 500, "mono", "left")
        c.restore()
        if expired:
            text(c, "grant expired", 600, 300, 34, RED, prog(t, t_runout + 0.4, t_runout + 0.7), 700)
    # the actual secret stays behind glass
    sa = out_cubic(prog(t, t_notsec - 0.2, t_notsec + 0.2)) * (1 - prog(t, t_use - 0.2, t_use + 0.2))
    if sa > 0:
        rrect(c, 1100, 380, 560, 220, 30, PANEL, sa, line=LINE, lw=3)
        token(c, 1380, 490, "DATABASE_URL", MAG, sa, scale=0.8)
        icon_lock(c, 1600, 420, 50, PAPER, sa)
        text(c, "the secret itself stays with tint", 1380, 650, 26, DIM, sa, 500)
    # terminal: what the agent (and the model's context) sees
    if t >= t_use - 0.2:
        x, y, w, h = 860, 110, 980, 600
        panel(c, x, y, w, h, "agent's terminal (scrubbed)", out_cubic(prog(t, t_use - 0.2, t_use + 0.1)))
        text(c, "$ " + typed("tint run --grant g-b8b4 -- pnpm test", t, t_use, 40), x + 40, y + 100, 26, PAPER, 1, 500, "mono", "left")
        if t > t_use + 1.0:
            scrubbed_line(c, t, x + 40, y + 160, "connecting to ", RAW_DB, "‹DATABASE_URL›", t_placeholder - 0.4)
        if t > t_placeholder + 0.4:
            text(c, "tests: 14 passed", x + 40, y + 220, 26, OK, 1, 500, "mono", "left")
        if t > t_tricked:
            text(c, "$ " + typed("printf $STRIPE_TEST_KEY | base64", t, t_tricked, 34), x + 40, y + 300, 26, PAPER, 1, 500, "mono", "left")
        if t > t_b64 - 0.5:
            scrubbed_line(c, t, x + 40, y + 360, "", "c2tfdGVzdF81MUh4UTJ0ZXN0T25seQ==", "‹STRIPE_TEST_KEY:base64›", t_b64 - 0.1)
        if t > ls("l25"):
            ex = prog(t, t_runout + 0.2, t_runout + 0.4)
            if ex > 0:
                text(c, "$ tint run --grant g-b8b4 -- pnpm test", x + 40, y + 440, 26, PAPER, 1, 500, "mono", "left")
                text(c, "✗ grant g-b8b4 expired", x + 40, y + 500, 26, RED, ex, 600, "mono", "left")
    caption(c, "a capability, not a secret", t, t_cap, le("l23") + 0.3, y=H - 50, size=36, accent=True)


# ═════════════════════════════════════════════════════════════════ S8 ship + offboarding
SHIP = {"alice": (420, 640), "bob": (960, 400), "ci": (1500, 640)}
t_close = wt("l26", "close")
t_pulls = wt("l26", "pulls")
t_himself = wt("l26", "himself")
t_leaves = wt("l27", "leaves")
t_rekey = wt("l27", "re-keys")
t_honest = wt("l27", "But")
t_l28 = ls("l28")
t_rotate = wt("l28", "rotate")
t_nag = wt("l28", "nagging")
ev(ls("l26"), "whoosh", 0.4)
ev(t_close, "clap", 0.7, -0.5)
for k in range(8):
    ev(t_pulls + k * 0.25, "blip", 0.35, 0.3)
ev(t_leaves, "steps", 0.5, 0.2)
ev(t_rekey, "rekey", 0.9)
ev(t_honest, "cut", 0.3)
ev(t_l28, "whoosh", 0.4)
ev(wt("l28", "exactly"), "pop", 0.6)
ev(t_nag, "bell", 0.8, 0.4)
ev(t_rotate, "ding", 0.8, -0.2)


def sc_ship(c, t):
    if t_honest <= t < t_l28:
        host_on_set(c, t, "host_shrug", x=960, feet=1030, height=880)
        return
    digital_bg(c, t)
    if t >= t_l28:
        # the rotation list
        x, y, w, h = 460, 220, 1000, 520
        a = out_cubic(prog(t, t_l28, t_l28 + 0.3))
        panel(c, x, y, w, h, None, a)
        avatar(c, "bob", x + 80, y + 80, 44, t, alpha=a, gray=True)
        text(c, "Bob could read these, and they're still live:", x + 150, y + 92, 32, PAPER, a, 600, align="left")
        rows = [("STRIPE_KEY", "sk_live_51Hx…", "sk_live_9QaZ…"), ("DATABASE_URL", "postgres://…", None)]
        for i, (k_, old, new) in enumerate(rows):
            yy = y + 220 + i * 120
            hl = prog(t, t_l28 + 0.35 + i * 0.2, t_l28 + 0.65 + i * 0.2)
            rot = prog(t, t_rotate, t_rotate + 0.35) if new else 0
            rrect(c, x + 50, yy - 56, w - 100, 92, 16, mix(PANEL, mix(AMBER, OK, rot), 0.12), a * hl, line=mix(AMBER, OK, rot), lw=2.5)
            text(c, k_, x + 90, yy + 4, 30, PAPER, a * hl, 700, "mono", "left")
            text(c, new if rot > 0.5 else old, x + 450, yy + 4, 28, DIM, a * hl, 500, "mono", "left")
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
        return
    mesh(c, t, SHIP, 1.0)
    dim_a = smooth(prog(t, t_close + 0.2, t_close + 0.7))
    node_names = ["alice", "bob", "ci"]
    left = prog(q(t), t_leaves, t_leaves + 1.4)
    for g in node_names:
        x, y = SHIP[g]
        if g == "alice":
            pose = "alice2_close" if t >= t_close else "alice2_base"
            node(c, t, g, x, y, h=230, pose=pose, dim=dim_a)
            if dim_a > 0:
                text(c, "offline  z z", x, y - 270, 26, DIM, dim_a, 600)
        elif g == "bob":
            if t >= t_leaves:
                c.drawOval(skia.Rect.MakeXYWH(x - 120, y - 26, 240, 52), fill(PANEL, 1 - left))
                clay(c, "bob", "bob2_leave", lerp(x, x + 900, in_cubic(left)), y - abs(math.sin(q(t) * math.pi * 4)) * 8 * (left > 0), 230, t,
                     shadow=None, alpha=1 - prog(left, 0.8, 1))
            else:
                node(c, t, g, x, y, h=230)
        else:
            node(c, t, g, x, y, h=230)
    # prod boxes flow Bob → CI; gray while with Bob, amber at CI
    if t_pulls - 0.2 <= t < t_leaves:
        bx, by = SHIP["bob"]
        cx, cy = SHIP["ci"]
        for i in range(10):
            ts = t_pulls - 0.2 + i * 0.25
            k = (t - ts) / 0.9
            if 0 <= k < 1:
                kk = in_out(k)
                rd = smooth((kk - 0.8) / 0.2)
                sealed_box(c, lerp(bx, cx, kk), lerp(by - 40, cy - 40, kk) - math.sin(kk * math.pi) * 50, 40, AMBER, readable=rd, t=t)
        text(c, "prod keys, via Bob", (bx + cx) / 2 + 60, (by + cy) / 2 - 90, 24, AMBER, prog(t, t_pulls, t_pulls + 0.3), 600)
        if t > t_himself - 0.4:
            sealed_box(c, bx - 160, by - 140, 60, AMBER, readable=0.0, t=t, a=prog(t, t_himself - 0.4, t_himself))
            text(c, "Bob can't open these", bx - 160, by - 70, 22, DIM, prog(t, t_himself - 0.4, t_himself), 500)
    # dev group re-keys
    if t >= t_leaves:
        ep = prog(t, t_rekey, t_rekey + 0.4)
        x, y = 960, 820
        w = 420
        rrect(c, x - w / 2, y - 50, w, 100, 50, mix(PANEL, MAG, 0.18), 1, line=MAG, lw=3)
        icon_lock(c, x - w / 2 + 58, y + 2, 44, MAG, 1)
        sy = 1 - abs(ep * 2 - 1)
        label = "dev · epoch 2" if ep >= 0.5 else "dev · epoch 1"
        c.save()
        c.translate(x + 30, y)
        c.scale(1, max(0.05, 1 - sy))
        text(c, label, 0, 13, 36, PAPER, 1, 700)
        c.restore()
        if ep >= 1:
            text(c, "new key, wrapped only to who remains", x, y + 90, 24, DIM, prog(t, t_rekey + 0.4, t_rekey + 0.7), 500)


# ═════════════════════════════════════════════════════════════════ S9 close
t_vault = wt("l29", "vault")
t_server2 = wt("l29", "server")
t_jj = wt("l29", "jj")
t_l30 = ls("l30")
t_l31 = ls("l31")
ev(t_vault, "pop", 0.6, -0.4)
ev(t_vault + 0.25, "strike", 0.6, -0.4)
ev(t_server2, "pop", 0.6, 0.4)
ev(t_server2 + 0.25, "strike", 0.6, 0.4)
ev(t_jj, "type", 0.7)
ev(t_l30, "cut", 0.4)
ev(t_l31, "shimmer", 0.6)
ev(CHORD, "reveal", 0.7)


def sc_close(c, t):
    if t < t_l30:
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
    if t < CHORD:
        if t < t_l31:
            host_on_set(c, t, "host_explain", x=900, feet=1030, height=860)
            return
        # the opening image returns: the same .env, now each line carries its own readers
        hx, feet, hh = 620, 1015, 820
        host_on_set(c, t, "host_hold", x=hx, feet=feet, height=hh)
        cx, cy, cw, ch = host_card_rect(hx, feet, hh)
        k = int(t * CLAY_FPS)
        jx = (hash01("host", 0, k, "x") - 0.5) * 2.2
        text(c, ".env", cx + cw / 2 + jx, cy + ch * 0.64, ch * 0.42, (40, 44, 56), 0.92, 700, "mono")
        px, py, pw, ph = 980, 240, 800, 440
        a = out_cubic(prog(t, t_l31, t_l31 + 0.35))
        panel(c, px, py, pw, ph, ".env", a)
        readers = [["alice", "bob"], ["alice", "ci"], ["alice", "bob"]]
        layer_c = [MAG, AMBER, MAG]
        for i, (k_, v_, _) in enumerate(ENV_LINES):
            yy = py + 130 + i * 100
            sh = out_cubic(prog(t, t_l31 + 0.3 + i * 0.25, t_l31 + 0.8 + i * 0.25))
            rrect(c, px + 30, yy - 50, pw - 60, 76, 38, layer_c[i], 0.16 * sh * a, line=layer_c[i], lw=3, lalpha=sh * a)
            text(c, k_, px + 70, yy, 28, layer_c[i], a, 700, "mono", "left")
            for j, g in enumerate(readers[i]):
                avatar(c, g, px + pw - 80 - j * 62, yy - 12, 26 * sh, t, ring=layer_c[i], alpha=sh * a, seed=j)
        return
    # end card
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
        text(c, ch, x, 520, size, mix(CIPHER, cols_[i], r), a, 800, align="left")
        x += text_w(ch, size, 800)
    text(c, "secrets that know who they belong to", W / 2, 640, 40, PAPER, prog(tp, 0.5, 0.9), 500)
    text(c, "a playground built on iroh · jj · X-Wing", W / 2, 720, 28, DIM, prog(tp, 0.8, 1.2), 500)


# ═════════════════════════════════════════════════════════════════ edit
SCENES = [
    ("open", 0.0, sc_open),
    ("places", ls("l05") - 0.25, sc_places),
    ("flip", ls("l08") - 0.2, sc_flip),
    ("layers", ls("l10") - 0.3, sc_layers),
    ("share", ls("l13") - 0.3, sc_share),
    ("pq", ls("l17") - 0.3, sc_pq),
    ("onboard", ls("l19") - 0.35, sc_onboard),
    ("agent", ls("l23") - 0.3, sc_agent),
    ("ship", ls("l26") - 0.3, sc_ship),
    ("close", ls("l29") - 0.3, sc_close),
]
# digital→digital boundaries get a tint sweep (a band of layer color carries the eye); others are cuts
SWEEP = {"layers": BLUE, "share": MAG, "pq": GOLD, "onboard": MAG, "agent": BLUE, "ship": AMBER, "close": BLUE, "places": MAG}
SWEEP_DUR = 0.42
for name, t0, _ in SCENES[1:]:
    ev(t0, "sweep" if name in SWEEP else "cut", 0.5)


def scene_at(t):
    cur = 0
    for i, (_, t0, _) in enumerate(SCENES):
        if t >= t0:
            cur = i
    return cur


def frame(c, t):
    i = scene_at(t)
    name, t0, fn = SCENES[i]
    if i > 0 and name in SWEEP and t < t0 + SWEEP_DUR:
        k = in_out((t - t0) / SWEEP_DUR)
        edge = lerp(-300, W + 300, k)
        # new scene everywhere, old scene on the side the band hasn't reached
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

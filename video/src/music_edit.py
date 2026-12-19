"""Edit two scores on their bar grids so the music follows the story (film v2).

Grids (measured):
  A "Curious Horizons"   95.70 BPM, bar 2.5076 s, phase 0.025 s. Bar 36 lift, 52 breakdown, 59 build, 60 return, 68 final chord.
  B (underscore)        100.0 BPM, bar 2.4000 s, phase 0.040 s. 0–7 intro, 8 groove, 16 full, 40 drop, 48 full, 64 outro, 72 end.

Plan:
  1  A bars 0–49 from film 0: prologue and "the idea"; fades out under r02 as the week begins.
  2  B edited [0,40) [8,40) [40,48) [56,72): starts under r02 so its drop (edited bar 72) lands on "But wait" (d01)
     and its ending lands with the last agent line.
  3  A again from the bar nearest B's ending (≈41) to 72: the reprise. Breakdown (bar 52) just before "But here's the honest part" (o04), final chord on the end card.
"""
import json, subprocess
from pathlib import Path

import numpy as np

import timeline as T

ROOT = Path(__file__).resolve().parent.parent
SR = 48000
GRID = {"A": (4 * 0.6269, 0.025, "score_A.mp3"), "B": (2.4, 0.040, "score_B.mp3")}
XF = 0.045


def bar_t(src, b):
    bar, ph, _ = GRID[src]
    return ph + b * bar


def load(name):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ROOT / "assets" / "music" / name), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(pcm, np.float32).reshape(-1, 2).copy()


def splice(src, x, segs):
    """Concatenate [a,b) bar ranges with equal-power crossfades on the bar lines; returns audio starting at bar segs[0][0]."""
    xf = int(XF * SR)
    pieces = [x[int(bar_t(src, a) * SR): min(int(bar_t(src, b) * SR) + xf, len(x))] for a, b in segs]
    fade = np.linspace(0, 1, xf)[:, None]
    out = [pieces[0][:-xf] if len(pieces) > 1 else pieces[0]]
    for i in range(1, len(pieces)):
        prev, cur = pieces[i - 1], pieces[i]
        out.append(prev[-xf:] * np.cos(fade * np.pi / 2) + cur[:xf] * np.sin(fade * np.pi / 2))
        out.append(cur[xf:-xf] if i < len(pieces) - 1 else cur[xf:])
    return np.concatenate(out)


def plan():
    t_drop = T.ls("d01") - 0.3
    b_start = t_drop - 72 * GRID["B"][0]            # film time of B's edited bar 0
    t_break = T.wt("o04", "But") - 0.35             # A bar 52 lands here
    b_end = b_start + 96 * GRID["B"][0]
    a2_bar = 52 - round((t_break - b_end) / GRID["A"][0])   # reprise starts on the bar nearest B's ending
    a2_start = t_break - (bar_t("A", 52) - bar_t("A", a2_bar))
    return {
        "A1": {"src": "A", "segs": [(0, 50)], "at": 0.0, "fade_in": 0.0, "fade_out": (T.wt("r02", "watch"), T.le("r02") + 0.8)},
        "B": {"src": "B", "segs": [(0, 40), (8, 40), (40, 48), (56, 72)], "at": b_start, "fade_in": 1.2, "fade_out": None},
        "A2": {"src": "A", "segs": [(a2_bar, 72)], "at": a2_start, "fade_in": 0.6, "fade_out": None},
        "marks": {"b_start": b_start, "drop": t_drop, "b_end": b_end, "a2_bar": a2_bar, "a2_start": a2_start,
                  "breakdown": t_break, "bar60": t_break + 8 * GRID["A"][0], "chord68": t_break + 16 * GRID["A"][0]},
    }


def render(out):
    p = plan()
    total = int((p["marks"]["chord68"] + 12) * SR)
    bus = np.zeros((total, 2), np.float32)
    srcs = {k: load(v[2]) for k, v in GRID.items()}
    for name in ("A1", "B", "A2"):
        sec = p[name]
        y = splice(sec["src"], srcs[sec["src"]], sec["segs"])
        n = len(y)
        g = np.ones(n, np.float32)
        if sec["fade_in"]:
            k = int(sec["fade_in"] * SR)
            g[:k] = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
        if sec["fade_out"]:
            f0, f1 = (int((f - sec["at"]) * SR) for f in sec["fade_out"])
            g[f0:f1] *= np.cos(np.linspace(0, np.pi / 2, f1 - f0)) ** 2
            g[f1:] = 0
        y = y * g[:, None]
        s = int(round(sec["at"] * SR))
        if s < 0:
            y, s = y[-s:], 0
        e = min(total, s + len(y))
        bus[s:e] += y[: e - s]
    np.save(out, bus)
    (ROOT / "build" / "music_marks.json").write_text(json.dumps(p["marks"], indent=1))
    return p["marks"]


if __name__ == "__main__":
    render(ROOT / "build" / "music.npy")
    m = plan()["marks"]
    print({k: round(v, 2) for k, v in m.items()})
    print("a03 ends", round(T.le("a03"), 2), " o01", round(T.ls("o01"), 2), " l31 ends", round(T.le("l31"), 2))

"""Edit score A on bar lines so its phrases follow the story.

Grid (measured): 95.70 BPM, bar = 2.5076 s, downbeat phase 0.025 s, 8-bar phrases from bar 4.
Plan:   bars 0–35, repeat phrase 28–35, bars 36–52 (52 = breakdown) → skip 53–58 → 59 (build) → 60–67 → 68+ outro
Lands:  bar 52 just before "But here's the honest part", bar 60 on "So instead of pretending", bar 68 (final chord) on the end card.
"""
import json, subprocess
from pathlib import Path

import numpy as np

import timeline as T

ROOT = Path(__file__).resolve().parent.parent
SR = 48000
BAR = 4 * 0.6269
PH = 0.025
SEGMENTS = [(0, 36), (28, 36), (36, 53), (59, 68), (68, 72)]  # [start_bar, end_bar) of source


def bar_t(b):
    return PH + b * BAR


def load(path):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(pcm, np.float32).reshape(-1, 2).copy()


def plan():
    """Return film time at which the music starts and where key bars land."""
    B = T.wt("l27", "But") - 0.35  # breakdown downbeat slightly ahead of the line
    # time from music start to the bar-52 downbeat in the edited stream
    pre = bar_t(36) + (bar_t(36) - bar_t(28)) + (bar_t(52) - bar_t(36))
    start = B - pre
    marks, t = {}, start
    for a, b in SEGMENTS:
        for k in range(a, b):
            marks.setdefault(k, t + (bar_t(k) - bar_t(a)))
        t += bar_t(b) - bar_t(a) if b < 72 else 0
    return start, B, marks


def render(out):
    src = load(ROOT / "assets" / "music" / "score_A.mp3")
    start, B, marks = plan()
    xf = int(0.045 * SR)
    pieces = []
    for a, b in SEGMENTS:
        s = int(bar_t(a) * SR)
        e = int(bar_t(b) * SR) if b < 72 else len(src)
        pieces.append(src[s:min(e + xf, len(src))])
    # each piece carries xf extra samples past its end; joins are equal-power crossfades
    fade = np.linspace(0, 1, xf)[:, None]
    parts = [pieces[0][:-xf]]
    for i in range(1, len(pieces)):
        prev, cur = pieces[i - 1], pieces[i]
        parts.append(prev[-xf:] * np.cos(fade * np.pi / 2) + cur[:xf] * np.sin(fade * np.pi / 2))
        parts.append(cur[xf:-xf] if i < len(pieces) - 1 else cur[xf:])
    outbuf = np.concatenate(parts)
    # place on the film clock
    lead = int(round(start * SR))
    if lead >= 0:
        outbuf = np.concatenate([np.zeros((lead, 2), np.float32), outbuf])
    else:
        outbuf = outbuf[-lead:]
    np.save(out, outbuf)
    info = {"music_start": start, "breakdown": B, "bar60": marks[60], "chord68": marks[68]}
    (ROOT / "build" / "music_marks.json").write_text(json.dumps(info, indent=1))
    return info


if __name__ == "__main__":
    s, B, m = plan()
    print(f"music starts at film {s:.2f}s; bar36 {m[36]:.2f}; breakdown(52) {m[52]:.2f}; build(59) {m[59]:.2f}; return(60) {m[60]:.2f}; chord(68) {m[68]:.2f}")
    print("l27 'But'", round(T.wt('l27', 'But'), 2), " l28 start", round(T.ls('l28'), 2), " l31", round(T.ls('l31'), 2), "→", round(T.le('l31'), 2))

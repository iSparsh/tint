"""Absolute timing for every narration line and word. Everything in the film keys off this."""
import json, subprocess, re
from functools import lru_cache
from pathlib import Path

import script

ROOT = Path(__file__).resolve().parent.parent
LINES_DIR = ROOT / "assets" / "voice" / "lines"
FPS = 60
W, H = 1920, 1080
LEAD = 0.9  # first words start here (opening image is already moving)


def _dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout)


@lru_cache(None)
def build():
    t = LEAD
    lines = {}
    order = []
    for scene, lid, text, gap in script.LINES:
        d = _dur(LINES_DIR / f"{lid}.mp3")
        words = json.loads((LINES_DIR / f"{lid}.words.json").read_text())
        lines[lid] = {"scene": scene, "start": t, "dur": d, "end": t + d, "text": text,
                      "words": [{"w": x["text"], "s": t + x["start"], "e": t + x["end"]} for x in words]}
        order.append(lid)
        t += d + gap
    scenes = {}
    for lid in order:
        sc = lines[lid]["scene"]
        scenes.setdefault(sc, [lines[lid]["start"], lines[lid]["end"]])
        scenes[sc][1] = lines[lid]["end"]
    return {"lines": lines, "order": order, "scenes": scenes, "end": t}


TL = build()
L = TL["lines"]


def ls(lid):
    return L[lid]["start"]


def le(lid):
    return L[lid]["end"]


def wt(lid, word, n=0, end=False):
    """Absolute time of the n-th occurrence of `word` (case/punct-insensitive) in line `lid`."""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    hits = [x for x in L[lid]["words"] if norm(x["w"]) == norm(word)]
    if not hits:
        raise KeyError(f"{word!r} not in {lid}: {[x['w'] for x in L[lid]['words']]}")
    x = hits[min(n, len(hits) - 1)]
    return x["e"] if end else x["s"]


def scene_span(name):
    return TL["scenes"][name]


if __name__ == "__main__":
    for lid in TL["order"]:
        l = L[lid]
        print(f"{l['scene']:8} {lid} {l['start']:7.2f} → {l['end']:7.2f}  {l['text'][:70]}")
    print("end", round(TL["end"], 2))

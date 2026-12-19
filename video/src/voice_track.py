"""Place every narration line on the film clock → build/voice.npy (48 kHz mono) + build/lipsync.npy (12 fps, 0..1)."""
import subprocess
from pathlib import Path

import numpy as np

import timeline as T

ROOT = Path(__file__).resolve().parent.parent
SR = 48000


def decode(p):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(pcm, np.float32)


def main(total):
    out = np.zeros(int(total * SR) + SR, np.float32)
    for lid in T.TL["order"]:
        x = decode(T.LINES_DIR / f"{lid}.mp3")
        # trim the codec's leading silence-padding handled by word timestamps (they're relative to file start)
        s = int(T.ls(lid) * SR)
        out[s:s + len(x)] += x
    np.save(ROOT / "build" / "voice.npy", out)
    hop = SR // 12
    n = len(out) // hop
    rms = np.sqrt(np.mean(out[: n * hop].reshape(n, hop) ** 2, axis=1))
    db = 20 * np.log10(rms + 1e-6)
    voiced = db[db > -45]
    lo, hi = np.percentile(voiced, 25), np.percentile(voiced, 92)
    lv = np.clip((db - lo) / (hi - lo), 0, 1)  # quieter syllables close, peaks open wide
    # stop-motion animators avoid single-frame flutter: smooth one step
    lv = np.maximum(lv, np.concatenate([[0], lv[:-1]]) * 0.6)
    np.save(ROOT / "build" / "lipsync.npy", lv.astype(np.float32))
    print("voice placed; lipsync frames", n, "mean level", round(float(lv.mean()), 3))


if __name__ == "__main__":
    import json
    marks = json.loads((ROOT / "build" / "music_marks.json").read_text()) if (ROOT / "build" / "music_marks.json").exists() else None
    main(T.TL["end"] + 4)

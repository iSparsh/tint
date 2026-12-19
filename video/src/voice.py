"""Record narration lines that don't have a take yet → assets/voice/lines/<id>.mp3 + .words.json (Fish S3 via OpenRouter).

  OPENROUTER_KEY_FILE=... .venv/bin/python src/voice.py [ids...]    (ids: force re-record those)
"""
import concurrent.futures as cf
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gen
import script

D = gen.ROOT / "assets" / "voice" / "lines"


def rec(lid, text):
    out = D / f"{lid}.mp3"
    gen.speech(text, out, voice=script.VOICE, speed=script.SPEED)
    return lid


if __name__ == "__main__":
    force = set(sys.argv[1:])
    todo = [(lid, text) for _, lid, text, _ in script.LINES if lid in force or not (D / f"{lid}.mp3").exists()]
    print("recording", [l for l, _ in todo])
    with cf.ThreadPoolExecutor(4) as ex:
        for r in ex.map(lambda a: rec(*a), todo):
            print("ok", r, flush=True)

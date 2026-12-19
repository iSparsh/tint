"""Transcribe narration takes for QA (fish-audio/transcribe-2-pro:free). Prints script text vs what was heard."""
import base64, concurrent.futures as cf, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import gen, script

D = gen.ROOT / "assets" / "voice" / "lines"


def heard(lid):
    b = base64.b64encode((D / f"{lid}.mp3").read_bytes()).decode()
    d = gen.post("/audio/transcriptions", {"model": "fish-audio/transcribe-2-pro:free", "input_audio": {"data": b, "format": "mp3"}})
    return d.get("text") or str(d)[:300]


if __name__ == "__main__":
    ids = sys.argv[1:]
    txt = {lid: t for _, lid, t, _ in script.LINES}
    with cf.ThreadPoolExecutor(4) as ex:
        for lid, h in zip(ids, ex.map(heard, ids)):
            clean = re.sub(r"\[[^\]]*\]|<[^>]*>|\|", "", txt[lid])
            print(f"{lid}\n  want: {' '.join(clean.split())}\n  got:  {h}\n", flush=True)

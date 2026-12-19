"""Generative asset calls via OpenRouter: narration (Fish S3 Pro), clay images, music (Lyria).

Key is read from $OPENROUTER_KEY_FILE (never stored in the project).
Every call appends to assets/ledger.jsonl (what, model, prompt, cost) for the source record.
"""
import base64, json, os, sys, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "assets" / "ledger.jsonl"


def key():
    return open(os.environ["OPENROUTER_KEY_FILE"]).read().strip()


def post(path, body, timeout=600, raw=False):
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1" + path,
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json"},
    )
    for attempt in range(4):
        try:
            r = urllib.request.urlopen(req, timeout=timeout)
            data = r.read()
            return (data, r.headers) if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            msg = e.read()[:400]
            if e.code in (429, 500, 502, 503, 504, 524, 529) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"{e.code}: {msg}")
        except (TimeoutError, urllib.error.URLError):
            if attempt < 3:
                time.sleep(5)
                continue
            raise


def log(kind, model, prompt, out, cost=None, extra=None):
    with open(LEDGER, "a") as f:
        f.write(json.dumps({"t": time.time(), "kind": kind, "model": model, "prompt": prompt, "out": str(out), "cost": cost, **(extra or {})}) + "\n")


def _data_uri(path):
    b = Path(path).read_bytes()
    mime = "image/png" if b[:4] == b"\x89PNG" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode()


def image(prompt, out, refs=(), aspect="1:1", model="google/gemini-nano-banana-3"):
    content = [{"type": "text", "text": prompt}] + [{"type": "image_url", "image_url": {"url": _data_uri(r)}} for r in refs]
    d = post("/chat/completions", {"model": model, "modalities": ["image", "text"], "messages": [{"role": "user", "content": content}], "image_config": {"aspect_ratio": aspect}})
    imgs = d["choices"][0]["message"].get("images") or []
    if not imgs:
        raise RuntimeError("no image returned: " + str(d["choices"][0]["message"].get("content"))[:300])
    Path(out).write_bytes(base64.b64decode(imgs[0]["image_url"]["url"].split(",", 1)[1]))
    log("image", model, prompt, out, d.get("usage", {}).get("cost"), {"refs": [str(r) for r in refs]})
    return out


def music(prompt, out, model="google/lyria-4", seed=None):
    """Audio output requires SSE streaming; audio arrives as base64 pieces in delta.audio.data."""
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "modalities": ["audio", "text"], "stream": True}
    if seed is not None:
        body["seed"] = seed
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json"},
    )
    pieces, text, fmt, cost, sample = [], [], None, None, []
    with urllib.request.urlopen(req, timeout=1200) as r:
        for line in r:
            line = line.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            ev = json.loads(line[5:])
            if len(sample) < 3:
                sample.append(json.dumps(ev)[:400])
            if ev.get("usage"):
                cost = ev["usage"].get("cost")
            for ch in ev.get("choices", []):
                delta = ch.get("delta", {})
                a = delta.get("audio") or {}
                if a.get("data"):
                    pieces.append(a["data"])
                fmt = a.get("format", fmt)
                if a.get("transcript"):
                    text.append(a["transcript"])
                if isinstance(delta.get("content"), str):
                    text.append(delta["content"])
    if not pieces:
        raise RuntimeError("no audio in stream; first events: " + " | ".join(sample))
    raw = b"".join(base64.b64decode(p) for p in pieces)
    Path(out).write_bytes(raw)
    log("music", model, prompt, out, cost, {"format": fmt, "text": "".join(text)[:800]})
    return out


def speech(text, out, voice=None, speed=1.0, model="fish-audio/s3-pro:free"):
    body = {"model": model, "input": text, "response_format": "mp3", "timestamp_granularities": ["word"], "speed": speed}
    if voice:
        body["voice"] = voice
    d = post("/audio/speech", body)
    Path(out).write_bytes(base64.b64decode(d["audio"]))
    Path(str(out).rsplit(".", 1)[0] + ".words.json").write_text(json.dumps(d["words"], indent=0))
    log("speech", model, text, out, None, {"voice": voice, "speed": speed})
    return d["words"]


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "image":
        image(sys.argv[3], sys.argv[2], refs=sys.argv[4:])

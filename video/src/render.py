"""Render: stills, contact sheets, and the full film as parallel piped segments.

  python src/render.py still 3.7 41.2 ...        → build/stills/t003.700.png
  python src/render.py sheet <t0> <t1> <n>       → build/sheets/sheet_<t0>_<t1>.jpg
  python src/render.py film [--workers 10] [--proxy]  → build/picture.mp4
"""
import os, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import skia

sys.path.insert(0, str(Path(__file__).parent))
import film
from engine import W, H, FPS, ROOT

BUILD = ROOT / "build"


def surface(scale=1.0):
    info = skia.ImageInfo.Make(int(W * scale), int(H * scale), skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    return skia.Surface.MakeRaster(info)


def draw(t, scale=1.0, surf=None):
    surf = surf or surface(scale)
    c = surf.getCanvas()
    c.save()
    c.scale(scale, scale)
    film.frame(c, t)
    c.restore()
    return surf


def still(t, out=None):
    out = out or BUILD / "stills" / f"t{t:07.3f}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    draw(t).makeImageSnapshot().save(str(out), skia.kPNG)
    return out


def sheet(t0, t1, n, cols=4, out=None):
    from PIL import Image, ImageDraw
    ts = [t0 + (t1 - t0) * i / max(1, n - 1) for i in range(n)]
    tw, th = 480, 270
    rows = (n + cols - 1) // cols
    im = Image.new("RGB", (cols * tw, rows * (th + 24)), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, t in enumerate(ts):
        s = draw(t, 0.25)
        arr = s.makeImageSnapshot().toarray()[:, :, :3]
        tile = Image.fromarray(np.ascontiguousarray(arr))
        x, y = (i % cols) * tw, (i // cols) * (th + 24)
        im.paste(tile, (x, y))
        d.text((x + 6, y + th + 4), f"{t:.2f}s", fill=(255, 255, 255))
    out = out or BUILD / "sheets" / f"sheet_{t0:07.2f}_{t1:07.2f}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, quality=88)
    return out


def segment(args):
    i, f0, f1, out, proxy = args
    scale = 0.5 if proxy else 1.0
    w, h = int(W * scale), int(H * scale)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast" if proxy else "slow", "-crf", "26" if proxy else "14",
           "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
           "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709", "-g", "120", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    surf = surface(scale)
    for f in range(f0, f1):
        c = surf.getCanvas()
        c.clear(skia.ColorBLACK)
        draw(f / FPS, scale, surf)
        p.stdin.write(surf.makeImageSnapshot().tobytes())
    p.stdin.close()
    p.wait()
    return i, p.returncode


def render_film(workers=10, proxy=False):
    nframes = int(round(film.END * FPS))
    seg_len = 360
    segs = []
    d = BUILD / ("segs_proxy" if proxy else "segs")
    d.mkdir(parents=True, exist_ok=True)
    for i, f0 in enumerate(range(0, nframes, seg_len)):
        out = d / f"seg_{i:03d}.mp4"
        segs.append((i, f0, min(nframes, f0 + seg_len), out, proxy))
    todo = [s for s in segs if not (s[3].exists() and s[3].stat().st_size > 1000)]
    t0 = time.time()
    with ProcessPoolExecutor(workers) as ex:
        for i, rc in ex.map(segment, todo):
            print(f"seg {i} rc={rc}  {time.time() - t0:.0f}s", flush=True)
            if rc != 0:
                raise SystemExit(f"segment {i} failed")
    lst = d / "list.txt"
    lst.write_text("".join(f"file '{s[3].name}'\n" for s in segs))
    out = BUILD / ("picture_proxy.mp4" if proxy else "picture.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
    print("wrote", out, nframes, "frames")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "still":
        for a in sys.argv[2:]:
            print(still(float(a)))
    elif cmd == "sheet":
        print(sheet(float(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])))
    elif cmd == "times":
        ts = [float(a) for a in sys.argv[3:]]
        from PIL import Image, ImageDraw
        cols = 3
        tw, th = 640, 360
        rows = (len(ts) + cols - 1) // cols
        im = Image.new("RGB", (cols * tw, rows * (th + 22)))
        d = ImageDraw.Draw(im)
        for i, t in enumerate(ts):
            arr = draw(t, 1 / 3).makeImageSnapshot().toarray()[:, :, :3]
            x, y = (i % cols) * tw, (i // cols) * (th + 22)
            im.paste(Image.fromarray(np.ascontiguousarray(arr)), (x, y))
            d.text((x + 6, y + th + 4), f"{t:.2f}s", fill=(255, 255, 255))
        out = BUILD / "sheets" / f"{sys.argv[2]}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=86)
        print(out)
    elif cmd == "film":
        w = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 10
        render_film(w, "--proxy" in sys.argv)

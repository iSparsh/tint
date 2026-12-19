"""Key the clay plates (chroma green → alpha + despill), register each character's poses to one box,
build head avatars, the blurred set, and the host lip-sync envelope."""
import json, subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CLAY = ROOT / "assets" / "clay"
OUT = ROOT / "build" / "keyed"
OUT.mkdir(parents=True, exist_ok=True)

GROUPS = {
    "host": ["host_base", "host_base_mid", "host_base_open", "host_blink", "host_explain", "host_explain_mid", "host_explain_open",
             "host_hold", "host_hold_mid", "host_hold_open", "host_surprised", "host_shrug", "host_shrug_mid", "host_shrug_open"],
    "alice": ["alice2_base", "alice2_approve", "alice2_close", "alice2_type", "alice2_sleep"],
    "bob": ["bob2_base", "bob2_wave", "bob2_joy", "bob2_oops", "bob2_leave", "bob2_approve", "bob2_read"],
    "robot": ["robot_base", "robot_work", "robot_puzzled"],
    "ci": ["ci_base"],
    "thief": ["thief_base"],
}


def key(path):
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR).astype(np.float32) / 255
    b, g, r = bgr[..., 0], bgr[..., 1], bgr[..., 2]
    d = g - np.maximum(r, b)  # green dominance
    a = 1 - np.clip((d - 0.06) / (0.20 - 0.06), 0, 1)
    a = cv2.GaussianBlur(a, (0, 0), 0.7)
    a = np.clip((a - 0.15) / 0.85, 0, 1)  # choke the fringe
    # keep only the largest connected blob (+ anything attached) to drop stray specks
    m = (a > 0.5).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n > 1:
        keep = np.zeros_like(m)
        areas = stats[1:, cv2.CC_STAT_AREA]
        for i, ar in enumerate(areas, 1):
            if ar > 0.02 * areas.max():
                keep[lab == i] = 1
        keep = cv2.dilate(keep, np.ones((5, 5), np.uint8))
        a = a * keep
    # despill: green can't exceed the max of red/blue by much near edges
    lim = np.maximum(r, b) * 1.04 + 0.01
    g2 = np.where(g > lim, lim + (g - lim) * 0.15, g)
    rgb = np.dstack([r, g2, b])
    return np.dstack([rgb, a])


def save_rgba(arr, path):
    bgra = np.dstack([arr[..., 2], arr[..., 1], arr[..., 0], arr[..., 3]])
    cv2.imwrite(str(path), (np.clip(bgra, 0, 1) * 255 + 0.5).astype(np.uint8))


def main():
    meta = {}
    for grp, names in GROUPS.items():
        plates = {n: key(CLAY / f"{n}.png") for n in names if (CLAY / f"{n}.png").exists()}
        ys, xs = [], []
        for p in plates.values():
            yy, xx = np.where(p[..., 3] > 0.05)
            ys += [yy.min(), yy.max()]
            xs += [xx.min(), xx.max()]
        pad = 24
        h0, w0 = next(iter(plates.values())).shape[:2]
        y0, y1 = max(min(ys) - pad, 0), min(max(ys) + pad, h0)
        x0, x1 = max(min(xs) - pad, 0), min(max(xs) + pad, w0)
        for n, p in plates.items():
            save_rgba(p[y0:y1, x0:x1], OUT / f"{n}.png")
        # feet line (lowest opaque row) and head box from the base plate, for shadows and avatars
        base = plates[names[0]][y0:y1, x0:x1]
        al = base[..., 3]
        rows = np.where(al.max(1) > 0.5)[0]
        feet = int(rows.max())
        top = int(rows.min())
        meta[grp] = {"w": int(x1 - x0), "h": int(y1 - y0), "feet": feet, "top": top}
        # avatar: square around the head (top ~42% of figure height)
        fig_h = feet - top
        head_h = int(fig_h * (0.46 if grp in ("host", "alice", "bob") else 0.5))
        cols = np.where(al[top:top + head_h].max(0) > 0.5)[0]
        cx = int((cols.min() + cols.max()) / 2)
        s = int(max(head_h, cols.max() - cols.min()) * 1.08)
        cy = top + head_h // 2
        crop = base[max(cy - s // 2, 0):cy + s // 2, max(cx - s // 2, 0):cx + s // 2]
        save_rgba(crop, OUT / f"avatar_{grp}.png")
        print(grp, meta[grp])
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))

    # set: upscale + soft depth of field on the wall, keep the tabletop crisper
    bg = cv2.imread(str(CLAY / "set_backdrop2.png"))
    bg = cv2.resize(bg, (1920, 1080), interpolation=cv2.INTER_LANCZOS4)
    blur = cv2.GaussianBlur(bg, (0, 0), 7)
    yy = np.linspace(0, 1, 1080)[:, None, None]
    wgt = np.clip((yy - 0.6) / 0.25, 0, 1) * 0.65  # floor stays sharper
    bg = (blur * (1 - wgt) + bg * wgt).astype(np.uint8)
    cv2.imwrite(str(OUT / "set_backdrop.png"), bg)


if __name__ == "__main__":
    main()

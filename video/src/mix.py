"""Sound: synthesized foley from film.EVENTS + narration + ducked score → build/mix.wav (−14 LUFS, ≤ −1 dBTP).

Every SFX is synthesized here (no third-party samples). Placement is absolute film seconds; stereo follows
the event's pan. The music ducks under the voice with a smooth sidechain.
"""
import subprocess, sys, json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

sys.path.insert(0, str(Path(__file__).parent))
import film
from engine import ROOT

SR = 48000
BUILD = ROOT / "build"
rng = np.random.default_rng(7)


def T(d):
    return np.arange(int(d * SR)) / SR


def env(n, a=0.002, d=0.1, curve=4.0):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) * curve / max(d, 1e-4))
    return e


def bp(x, lo, hi, order=2):
    sos = butter(order, [lo, hi], btype="band", fs=SR, output="sos")
    return sosfilt(sos, x)


def lp(x, f, order=2):
    return sosfilt(butter(order, f, btype="low", fs=SR, output="sos"), x)


def hp(x, f, order=2):
    return sosfilt(butter(order, f, btype="high", fs=SR, output="sos"), x)


def noise(d):
    return rng.standard_normal(int(d * SR))


def sine_sweep(f0, f1, d, phase=0):
    t = T(d)
    f = f0 * (f1 / f0) ** (t / d)
    return np.sin(2 * np.pi * np.cumsum(f) / SR + phase)


def tone(f, d, harm=(1.0,), dec=6.0):
    t = T(d)
    x = sum(a * np.sin(2 * np.pi * f * (i + 1) * t) for i, a in enumerate(harm))
    return x * np.exp(-t * dec)


def norm(x, peak=1.0):
    m = np.max(np.abs(x)) + 1e-9
    return x / m * peak


# ── the palette: soft, woody, "clay studio" foley + clean digital ticks ────────
def s_pop():
    d = 0.09
    x = sine_sweep(900, 420, d) * env(int(d * SR), 0.001, 0.04, 3)
    return norm(x, 0.8)


def s_tick():
    x = bp(noise(0.03), 2500, 6000) * env(int(0.03 * SR), 0.0005, 0.008, 3)
    return norm(x, 0.5)


def s_type():
    out = np.zeros(int(0.7 * SR))
    for k in range(9):
        o = int((k * 0.065 + rng.random() * 0.02) * SR)
        c = bp(noise(0.025), 1800 + rng.random() * 1500, 7000) * env(int(0.025 * SR), 0.0005, 0.006, 3)
        out[o:o + len(c)] += c * (0.6 + 0.4 * rng.random())
    return norm(out, 0.55)


def s_whoosh(d=0.45, lo=300, hi=2400):
    n = noise(d)
    t = T(d)
    e = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 2
    # moving band
    a = bp(n, lo, hi) * e
    return norm(lp(a, 5000), 0.6)


def s_swish():
    return s_whoosh(0.22, 800, 5000) * 0.8


def s_sweep():
    return s_whoosh(0.4, 400, 3600) * 0.7


def s_cut():
    # tiny transient so a hard cut is felt, not heard
    x = lp(noise(0.05), 1200) * env(int(0.05 * SR), 0.001, 0.02, 3)
    return norm(x, 0.35)


def s_stamp():
    d = 0.45
    thump = tone(70, d, (1, 0.4), 12) + 0.5 * sine_sweep(160, 50, d) * np.exp(-T(d) * 18)
    slap = bp(noise(d), 400, 3000) * env(int(d * SR), 0.0005, 0.03, 3)
    return norm(thump + 0.8 * slap, 1.0)


def s_hop():
    d = 0.18
    return norm(sine_sweep(320, 820, d) * np.sin(np.pi * T(d) / d) * 0.8, 0.5)


def s_land():
    d = 0.2
    x = tone(140, d, (1, 0.3), 25) + 0.4 * lp(noise(d), 900) * env(int(d * SR), 0.001, 0.03, 3)
    return norm(x, 0.6)


def s_thud():
    d = 0.35
    return norm(tone(58, d, (1, 0.5, 0.2), 14) + 0.3 * lp(noise(d), 300) * np.exp(-T(d) * 20), 0.8)


def s_alarm():
    d = 1.1
    t = T(d)
    f = 660 + 220 * (np.floor(t * 6) % 2)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.5 + 0.2 * np.sin(4 * np.pi * np.cumsum(f) / SR)
    x *= np.exp(-t * 2.0) * np.minimum(1, t / 0.01)
    return norm(lp(x, 4000), 0.5)


def s_crumble():
    d = 0.9
    out = np.zeros(int(d * SR))
    for k in range(14):
        o = int(rng.random() * 0.7 * SR)
        g = tone(90 + rng.random() * 200, 0.15, (1, 0.5), 30) + 0.5 * bp(noise(0.15), 200, 2000) * np.exp(-T(0.15) * 40)
        out[o:o + len(g)] += g * (0.4 + 0.6 * rng.random())
    return norm(out, 0.8)


def chord(fs, d, dec=2.5, harm=(1, 0.35, 0.12)):
    return sum(tone(f, d, harm, dec) for f in fs)


def s_shimmer():
    d = 1.3
    x = sum(tone(f, d, (1, 0.2), 2.5) * np.minimum(1, T(d) / (0.05 + i * 0.07)) for i, f in enumerate([880, 1108.7, 1318.5, 1760]))
    return norm(x, 0.45)


def s_reveal():
    d = 2.2
    low = tone(98, d, (1, 0.5, 0.25), 1.4)
    bell = chord([392, 587.3, 784, 1174.7], d, 1.8)
    return norm(low * 0.7 + bell * 0.5 + 0.15 * s_whoosh(d, 200, 1500)[: int(d * SR)], 0.8)


def s_zip():
    d = 0.32
    return norm(bp(noise(d), 1500, 6000) * np.sin(np.pi * T(d) / d) + 0.4 * sine_sweep(500, 1600, d) * np.sin(np.pi * T(d) / d), 0.5)


def s_lock():
    d = 0.25
    c1 = bp(noise(0.02), 2000, 8000) * env(int(0.02 * SR), 0.0003, 0.004, 3)
    c2 = tone(1800, 0.08, (1, 0.5), 60)
    out = np.zeros(int(d * SR))
    out[: len(c1)] += c1
    o = int(0.07 * SR)
    out[o:o + len(c2)] += c2 * 0.6
    out[o:o + len(c1)] += c1
    out += 0.3 * np.pad(tone(220, 0.15, (1,), 30), (0, len(out) - int(0.15 * SR)))
    return norm(out, 0.7)


def s_unlock():
    l = s_lock()
    c = chord([659.3, 987.8], 0.75, 4)
    out = np.zeros(int(0.9 * SR))
    out[: len(l)] += l
    o = int(0.1 * SR)
    out[o:o + len(c)] += 0.5 * c
    return norm(out, 0.7)


def s_blip():
    d = 0.06
    return norm(tone(1400 + rng.random() * 600, d, (1,), 50), 0.35)


def s_dial():
    d = 0.7
    out = np.zeros(int(d * SR))
    for k, f in enumerate([1209, 1336, 1477, 1633]):
        x = tone(f, 0.08, (1,), 20)
        o = int(k * 0.11 * SR)
        out[o:o + len(x)] += x
    return norm(out, 0.4)


def s_buzz_soft():
    d = 0.35
    t = T(d)
    x = np.sign(np.sin(2 * np.pi * 110 * t)) * np.exp(-t * 6)
    return norm(lp(x, 1200), 0.35)


def s_buzz():
    d = 0.5
    t = T(d)
    x = (np.sign(np.sin(2 * np.pi * 98 * t)) + 0.5 * np.sign(np.sin(2 * np.pi * 147 * t))) * np.minimum(1, t / 0.005) * np.exp(-t * 3)
    return norm(lp(x, 2200), 0.6)


def s_twist():
    d = 1.0
    t = T(d)
    a = sine_sweep(200, 600, d) * np.sin(np.pi * t / d)
    b = sine_sweep(300, 900, d, 1.0) * np.sin(np.pi * t / d)
    return norm(a + 0.6 * b + 0.3 * bp(noise(d), 600, 3000) * np.sin(np.pi * t / d), 0.5)


def s_rec():
    d = 0.3
    return norm(tone(1000, d, (1,), 12) * (T(d) < 0.12), 0.35)


def s_zap():
    d = 0.6
    t = T(d)
    x = np.sin(2 * np.pi * np.cumsum(2000 * np.exp(-t * 8) + 150) / SR) * np.exp(-t * 5)
    return norm(x + 0.2 * bp(noise(d), 3000, 9000) * np.exp(-t * 10), 0.5)


def s_deflect():
    d = 1.0
    t = T(d)
    ping = chord([1567, 2349], d, 4.5, (1, 0.2))
    clank = bp(noise(d), 1500, 5000) * np.exp(-t * 40)
    return norm(ping + 0.8 * clank, 0.7)


def s_steps():
    d = 1.0
    out = np.zeros(int(d * SR))
    for k in range(4):
        x = lp(noise(0.06), 700) * env(int(0.06 * SR), 0.001, 0.015, 3) + 0.4 * tone(110, 0.06, (1,), 50)
        o = int(k * 0.21 * SR)
        out[o:o + len(x)] += x
    return norm(out, 0.5)


def s_chime():
    d = 1.4
    out = np.zeros(int(d * SR))
    for k, f in enumerate([784, 1046.5, 1318.5]):
        x = tone(f, 1.0, (1, 0.25), 3.5)
        o = int(k * 0.09 * SR)
        out[o:o + len(x)] += x
    return norm(out, 0.55)


def s_key():
    d = 0.4
    out = np.zeros(int(d * SR))
    for k in range(3):
        x = tone(3200 + 400 * k, 0.12, (1,), 30)
        o = int(k * 0.05 * SR)
        out[o:o + len(x)] += x
    return norm(out, 0.3)


def s_sparkle():
    d = 1.5
    out = np.zeros(int(d * SR))
    notes = [1046.5, 1318.5, 1568, 2093, 2637, 3136]
    for k in range(14):
        f = notes[k % len(notes)] * (1 + 0.003 * rng.standard_normal())
        x = tone(f, 0.5, (1,), 9)
        o = int(k * 0.06 * SR)
        out[o:o + len(x)] += x * (1 - k / 18)
    return norm(out, 0.5)


def s_ding():
    return norm(chord([1318.5, 1975.5], 1.0, 4.0, (1, 0.15)), 0.5)


def s_card():
    d = 0.35
    return norm(bp(noise(d), 900, 5000) * env(int(d * SR), 0.01, 0.08, 3) + 0.4 * tone(520, d, (1,), 14), 0.5)


def s_scrub():
    d = 0.5
    t = T(d)
    x = bp(noise(d), 2000, 7000) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 18 * t))) * np.sin(np.pi * t / d)
    return norm(x + 0.4 * sine_sweep(1200, 500, d) * np.sin(np.pi * t / d), 0.45)


def s_expire():
    d = 0.9
    t = T(d)
    return norm(sine_sweep(700, 180, d) * np.exp(-t * 3) + 0.3 * lp(noise(d), 600) * np.exp(-t * 6), 0.55)


def s_clap():
    d = 0.3
    return norm(tone(240, d, (1, 0.6), 20) + 0.6 * bp(noise(d), 600, 2500) * np.exp(-T(d) * 40), 0.5)


def s_rekey():
    d = 1.0
    out = np.zeros(int(d * SR))
    l = s_lock()
    out[: len(l)] += l
    c = chord([523.3, 784], 0.8, 4)
    o = int(0.12 * SR)
    out[o:o + len(c)] += c * 0.5
    return norm(out, 0.7)


def s_bell():
    d = 1.0
    t = T(d)
    x = chord([1760, 2217], d, 3, (1,)) * (0.6 + 0.4 * np.sin(2 * np.pi * 22 * t))
    return norm(x, 0.35)


def s_strike():
    d = 0.25
    return norm(bp(noise(d), 1200, 6000) * np.sin(np.pi * T(d) / d) ** 2, 0.4)


SFX = {k[2:]: v for k, v in globals().items() if k.startswith("s_")}
LEVEL = -20.0  # dBFS-ish base level for SFX before per-event gain


def place(bus, x, t, gain, pan):
    o = int(round(t * SR))
    if o < 0:
        x = x[-o:]
        o = 0
    n = min(len(x), bus.shape[0] - o)
    if n <= 0:
        return
    th = (pan + 1) * np.pi / 4
    bus[o:o + n, 0] += x[:n] * gain * np.cos(th)
    bus[o:o + n, 1] += x[:n] * gain * np.sin(th)


def build():
    dur = film.END + 0.6
    N = int(dur * SR)
    voice = np.load(BUILD / "voice.npy")[:N]
    voice = np.pad(voice, (0, N - len(voice)))
    music = np.load(BUILD / "music.npy")[:N]
    music = np.pad(music, ((0, N - len(music)), (0, 0)))
    # sidechain: smooth voice envelope → duck the score ~7 dB under narration
    e = np.abs(voice)
    e = lp(e, 4.0, 1)
    e = e / (np.percentile(e[e > 1e-4], 90) + 1e-9)
    duck = 1 - 0.55 * np.clip(e, 0, 1)
    duck = lp(duck, 3.0, 1)
    # tail: let the final chord ring, then fade to silence for a clean stationary end
    t = np.arange(N) / SR
    fade = np.clip((dur - 0.3 - t) / 2.2, 0, 1)
    music = music * duck[:, None] * fade[:, None] * 0.42

    sfx = np.zeros((N, 2))
    base = 10 ** (LEVEL / 20)
    counts = {}
    for (te, kind, g, pan) in sorted(film.EVENTS):
        if kind not in SFX:
            print("missing sfx", kind)
            continue
        counts[kind] = counts.get(kind, 0) + 1
        place(sfx, SFX[kind](), te, base * g * 4.2, pan)
    sfx = hp(sfx.T, 60).T
    vo = np.stack([voice, voice], 1) * 0.95
    mix = vo + music + sfx
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.9
    raw = BUILD / "mix_raw.wav"
    write_wav(raw, mix)
    write_wav(BUILD / "stem_sfx.wav", sfx)
    write_wav(BUILD / "stem_music.wav", music)
    # loudness: two-pass loudnorm to −14 LUFS, −1.5 dBTP
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    js = r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1]
    m = json.loads(js)
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
          f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=48000")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", af, "-ar", "48000", str(BUILD / "mix.wav")], check=True)
    print("events", sum(counts.values()), counts)
    print("measured", m["input_i"], m["input_tp"])


def write_wav(path, x):
    import wave
    x = np.clip(x, -1, 1)
    pcm = (x * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    build()

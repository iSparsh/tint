"""Round 2: score candidates, the host (matched to the 'Curious Storyteller' voice), chibi cast, poses, mouths.

Stage A: bases (text-only).  Stage B: poses edited from bases.  Stage C: mouth shapes edited from poses.
Editing from a reference keeps identity consistent; small drift between frames reads as stop-motion boil.
"""
import concurrent.futures as cf
import sys, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gen

A = gen.ROOT / "assets"
C = A / "clay"
STYLE = ("Handmade stop-motion claymation puppet photographed on a miniature set: plasticine with visible fingerprints and "
         "tool marks, hand-sculpted forms, matte surfaces, warm soft key light from the upper left. Original character design, "
         "not based on any existing studio, film or game. ")
CHIBI = ("A small, chunky cartoon clay figure with video-game-character proportions: an oversized round head about 40% of the "
         "total height, a short stubby body, short limbs, simple mitten-like hands, big expressive bead eyes. Toy-like and cute. ")
KEY = ("Full body, centered, isolated on a perfectly flat, evenly lit, solid chroma-green background (#00B140): no floor, no "
       "cast shadow, no gradient, no props touching the edges. Absolutely no green on the character. ")
EDIT = ("Use the attached image as the exact reference: same character, same clay sculpt, same colors, same lighting, same "
        "camera, same framing and scale, same flat chroma-green background. ")

bases = {
    "host_base": STYLE + CHIBI + KEY + "The host: a curious, friendly science-explainer presenter. Messy chestnut-brown clay hair, round "
                 "thin black glasses, light skin with rosy cheeks, a navy-blue cardigan over a cream t-shirt with a tiny gold padlock "
                 "pin, charcoal trousers, red sneakers. Standing facing the camera, slightly turned to the right, arms relaxed, mouth "
                 "closed in a gentle smile.",
    "alice2_base": STYLE + CHIBI + KEY + "Alice: a confident software engineer. Short rounded purple bob haircut, rosy cheeks, a magenta "
                   "hoodie, dark navy trousers, white sneakers, holding a tiny slate-gray laptop under one arm. Three-quarter view "
                   "facing right, small confident smile.",
    "bob2_base": STYLE + CHIBI + KEY + "Bob: a sweet, slightly anxious new teammate. Rust-orange knit beanie, mustard-yellow chunky sweater, "
                 "brown trousers, big round friendly eyes, a tiny clay mustache. Three-quarter view facing left, arms relaxed.",
    "set_backdrop2": STYLE + "A soft, out-of-focus miniature claymation studio backdrop: a warm muted slate-blue plasticine wall with "
                     "hand-pressed texture, a couple of blurry clay shelves with tiny props, a wooden tabletop floor in the foreground. "
                     "Completely empty: no characters, no creatures, no people. Cinematic 16:9, gentle vignette.",
}
poses = {  # name: (base, instruction)
    "host_explain": ("host_base", "Change only the pose: he raises his right hand to shoulder height, palm open, explaining something "
                     "enthusiastically; mouth closed."),
    "host_hold": ("host_base", "Change only the pose: he holds up a small blank cream-colored clay card (like an index card, nothing "
                  "written on it) at chest height in both hands, showing it to the camera; mouth closed."),
    "host_surprised": ("host_base", "Change only the expression and pose: eyebrows raised high, eyes wide behind the glasses, both hands "
                       "up near his cheeks in delighted surprise; mouth open in a small round 'oh'."),
    "host_shrug": ("host_base", "Change only the pose and expression: a gentle, honest shrug with both palms up, eyebrows slightly "
                   "tilted, a soft wry smile; mouth closed."),
    "host_blink": ("host_base", "Change only the eyes: both eyes gently closed in a blink. Everything else identical."),
    "alice2_approve": ("alice2_base", "Change only the pose: she gives a cheerful thumbs-up with her free hand, smiling."),
    "alice2_close": ("alice2_base", "Change only the pose: she holds the little laptop closed against her chest with both arms and gives "
                     "a sleepy, contented smile with eyes half closed, as if heading home."),
    "bob2_wave": ("bob2_base", "Change only the pose: he waves hello shyly with one hand raised."),
    "bob2_joy": ("bob2_base", "Change only the pose and expression: both arms raised in joyful amazement, mouth open in a happy grin."),
    "bob2_oops": ("bob2_base", "Change only the pose and expression: both hands on his cheeks, sheepish 'oops' grimace, eyebrows up."),
    "bob2_leave": ("bob2_base", "Change only the pose: he carries a small cardboard box of desk things in both arms, turned slightly "
                   "away, with a bittersweet little smile, as if leaving the office."),
    "robot_work": ("robot_base", "Change only the pose: the robot holds a tiny clay tablet and taps it busily; its screen face shows two "
                   "focused dot eyes."),
    "robot_puzzled": ("robot_base", "Change only the expression and pose: the screen face shows a puzzled squiggle mouth and one raised "
                      "dot eye; one mitten hand scratches the side of its head."),
}
MOUTH = {
    "mid": "Change ONLY the mouth: slightly open, mid-word, showing a hint of dark mouth interior. Nothing else changes at all.",
    "open": "Change ONLY the mouth: open wide as if saying 'ah' mid-sentence, dark clay mouth interior with a small tongue. Nothing else changes at all.",
}
talkers = ["host_base", "host_explain", "host_hold", "host_shrug"]
music = {
    "score_A": ("Instrumental original score for a short, curious science-explainer documentary. Playful and wondering: pizzicato "
                "strings, marimba, glockenspiel and felt piano over warm analog synth pads and soft brushed percussion, about 96 BPM. "
                "Starts intimate and intriguing, builds momentum through the middle with a lift around the two-thirds point, a brief "
                "thoughtful breakdown, then a confident, warm resolved ending on a clean final chord. No vocals. About 3 minutes. "
                "Keep the mid-range uncluttered for a voice-over."),
    "score_B": ("Instrumental original underscore for a modern tech explainer documentary. Bright plucked arpeggiated synths, glassy "
                "bells, warm sub bass, soft kick and tight claps, airy pads; discovery and quiet confidence, about 100 BPM. Gentle "
                "intro, a groove that develops in layers, a short suspenseful drop in the middle, then a hopeful build to a clean, "
                "definite ending. No vocals. About 3 minutes. Keep the mid-range clear for a voice-over."),
}


def img(name, prompt, refs=(), aspect="3:4"):
    out = C / f"{name}.png"
    if out.exists():
        return f"skip {name}"
    try:
        gen.image(prompt, out, refs=refs, aspect=aspect)
        return f"ok {name}"
    except Exception as e:
        traceback.print_exc()
        return f"FAIL {name}: {e}"


def mus(name, prompt):
    out = A / "music" / f"{name}.mp3"
    if out.exists():
        return f"skip {name}"
    try:
        gen.music(prompt, out)
        return f"ok {name}"
    except Exception as e:
        traceback.print_exc()
        return f"FAIL {name}: {e}"


if __name__ == "__main__":
    with cf.ThreadPoolExecutor(8) as ex:
        mfuts = [ex.submit(mus, k, v) for k, v in music.items()]
        for r in ex.map(lambda kv: img(kv[0], kv[1], aspect="16:9" if kv[0].startswith("set") else "3:4"), bases.items()):
            print(r, flush=True)
        for r in ex.map(lambda kv: img(kv[0], EDIT + kv[1][1], refs=[C / f"{kv[1][0]}.png"]), poses.items()):
            print(r, flush=True)
        jobs = [(f"{t}_{m}", EDIT + inst, [C / f"{t}.png"]) for t in talkers for m, inst in MOUTH.items()]
        for r in ex.map(lambda j: img(*j), jobs):
            print(r, flush=True)
        for f in mfuts:
            print(f.result(), flush=True)

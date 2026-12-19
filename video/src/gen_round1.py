"""Round 1 (voice-independent): score candidates + supporting clay cast + sets."""
import concurrent.futures as cf
import sys, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gen

A = gen.ROOT / "assets"
STYLE = ("Handmade stop-motion claymation puppet photographed on a miniature set: plasticine with visible "
         "fingerprints and tool marks, slightly lumpy hand-sculpted forms, matte surfaces, warm soft key light from the "
         "upper left, gentle soft shadow. Original character design, not based on any existing studio or film. ")
KEY = ("Full body, centered, standing on nothing, isolated on a perfectly flat, evenly lit, solid chroma-green "
       "background (#00B140) with no floor, no shadows on the background, no gradient. No green anywhere on the character. ")

cast = {
    "alice_base": STYLE + KEY + "Alice: a friendly software engineer woman in her thirties with a short rounded purple bob haircut, "
                  "rosy clay cheeks, simple bead eyes with clay eyelids, a magenta hoodie, dark navy trousers, small white sneakers. "
                  "She holds a small slate-gray laptop under one arm and gives a confident little smile. Three-quarter view facing right.",
    "bob_base": STYLE + KEY + "Bob: a warm, slightly anxious junior developer man in his twenties, tall and lanky, with a rust-orange knit beanie, "
                "mustard-yellow chunky sweater, brown corduroy trousers, big round friendly bead eyes, a small clay mustache. "
                "Hands in a relaxed open pose. Three-quarter view facing left.",
    "robot_base": STYLE + KEY + "Agent: a small cute AI-agent robot made of cream-white plasticine with coral-red accents, a rounded boxy body on two "
                  "stubby legs, a rounded black screen face showing two simple glowing white dot eyes and a small smile line, one antenna "
                  "topped with a tiny coral bulb, little mitten hands. Front three-quarter view.",
    "ci_base": STYLE + KEY + "CI runner: a squat clay server tower character, charcoal gray plasticine with a column of tiny amber clay status lights, "
               "two stubby clay legs, a tiny painted face with sleepy, dependable eyes, a little hard hat in amber. Front three-quarter view.",
}
sets = {
    "set_desk": STYLE + "Wide establishing shot of a cozy miniature claymation workshop desk set, no characters: a plasticine desk with a chunky "
                "clay laptop, a mug, tiny sticky notes, a pinboard with string, warm lamp light, shallow depth of field, room on the "
                "left third of frame for a character to stand. Cinematic 16:9.",
    "set_backdrop": STYLE + "A soft, out-of-focus miniature claymation backdrop wall in warm muted teal-gray with subtle hand-pressed texture, "
                    "a few blurry clay props on shelves in the background, empty foreground. Cinematic 16:9, gentle vignette.",
}
music = {
    "score_A": ("Instrumental original score for a short, curious science-explainer documentary (like a thoughtful YouTube science channel). "
                "Playful and wondering: pizzicato strings, marimba, glockenspiel and felt piano over warm analog synth pads and soft "
                "brushed percussion, about 96 BPM. Starts intimate and intriguing, builds momentum through the middle with a lift around "
                "the two-thirds point, a brief thoughtful breakdown, then a confident, warm resolved ending with a clean final chord. "
                "No vocals. About 3 minutes long. Leave space for a voice-over (mid-range kept uncluttered)."),
    "score_B": ("Instrumental original underscore for a modern tech explainer documentary. Bright plucked arpeggiated synths, glassy bells, "
                "warm sub bass, soft kick and tight claps, airy pads; a sense of discovery and quiet confidence, about 100 BPM. "
                "Gentle intro, a groove that develops in layers, a short suspenseful drop in the middle, then a hopeful build to a clean, "
                "definite ending. No vocals. About 3 minutes long. Mid-range kept clear for voice-over."),
}


def run(job):
    kind, name, prompt = job
    try:
        if kind == "img":
            gen.image(prompt, A / "clay" / f"{name}.png", aspect="16:9" if name.startswith("set") else "3:4")
        else:
            gen.music(prompt, A / "music" / f"{name}.mp3")
        return f"ok {name}"
    except Exception as e:
        traceback.print_exc()
        return f"FAIL {name}: {e}"


jobs = [("mus", k, v) for k, v in music.items()] + [("img", k, v) for k, v in {**cast, **sets}.items()]
with cf.ThreadPoolExecutor(6) as ex:
    for r in ex.map(run, jobs):
        print(r, flush=True)

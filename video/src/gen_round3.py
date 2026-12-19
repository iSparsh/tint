"""Round 3 (film v2): extra poses for the one-week story, edited from the round-2 bases so identity stays locked."""
import concurrent.futures as cf, sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import gen
from gen_round2 import STYLE, CHIBI, KEY, EDIT, C  # noqa

poses = {
    "alice2_type": ("alice2_base", "Change only the pose: she holds the little open laptop in the crook of one arm and types on it with the "
                    "other hand, focused, small determined smile, looking at the screen."),
    "alice2_sleep": ("alice2_base", "Change only the pose and expression: she is fast asleep standing up, hugging the closed little laptop, "
                     "head tilted to one side, eyes closed, mouth slightly open, peaceful."),
    "bob2_approve": ("bob2_base", "Change only the pose: he gives a confident thumbs-up with one hand, a proud warm smile."),
    "bob2_read": ("bob2_base", "Change only the pose: he holds a tiny slate-gray phone up in front of him with both hands and looks at it, "
                  "concentrating, as if checking a number on the screen."),
}
thief = STYLE + CHIBI + KEY + ("A comic burglar: a sneaky but harmless-looking little clay figure in a black-and-white striped sweater, a black "
                              "knit beanie and a small black eye mask, tiptoeing, hugging a stolen tiny slate-gray laptop to his chest, "
                              "mischievous grin. Three-quarter view facing right.")


def img(name, prompt, refs=()):
    out = C / f"{name}.png"
    if out.exists():
        return f"skip {name}"
    try:
        gen.image(prompt, out, refs=refs, aspect="3:4")
        return f"ok {name}"
    except Exception as e:
        traceback.print_exc()
        return f"FAIL {name}: {e}"


if __name__ == "__main__":
    jobs = [(n, EDIT + inst, [C / f"{b}.png"]) for n, (b, inst) in poses.items()] + [("thief_base", thief, [])]
    with cf.ThreadPoolExecutor(5) as ex:
        for r in ex.map(lambda j: img(*j), jobs):
            print(r, flush=True)

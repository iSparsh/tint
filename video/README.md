# tint: explainer film

`out/tint_explainer.mp4` is the master: 1920×1080, 60p, H.264 (Rec.709 tags), AAC 256k, about 7:02, mastered to −14 LUFS integrated.
`docs/media/tint_explainer.mp4` is the 1080p30 web copy linked from the README.
The film is hosted for playback on YouTube: https://youtu.be/tg9BMg6ranU

The film is mixed media. People are claymation (12 fps stop-motion boil, with the host lip-synced); the system is drawn as diagrams. One visual rule runs throughout: **color means you can open it; frosted gray means you hold it but can't.**

## Story (v2)

It's written for someone who has never heard of tint. Each scenario shows the team's problem first, then how tint answers it.

| Part | Scenes | What the viewer learns |
|---|---|---|
| Prologue | open · places · flip | Secrets are protected by *where* they sit; what if protection travelled with the secret? |
| The idea | layers · share · pq · recap | Policy routes files into layers. Every peer holds every box, but only keyholders open them. The locks are post-quantum (CNSA 2.0 via AWS-LC). |
| Monday | team · setup | `tint init`, the `dev` and `prod` groups, and prod's two-person rule |
| Tuesday | join · work | Pairing ceremony (same 8 digits = nobody in the middle), async safety numbers, `tint run`, the leak guard |
| Wednesday | mailbox | Nobody online: the git remote parks sealed boxes on a hidden ref |
| Thursday | prod · dag | Quorum: a stolen laptop can't add anyone alone. Concurrent changes form a DAG that every laptop sorts identically; removal wins. |
| Friday | agent | Capabilities instead of secrets, scrubbed output, expiring grants, agents never vote |
| Three months later | offboard | Removal, self-healing rekey, and the honest limit: rotate what they saw |
| Close | close | Research prototype: fork it. |

## Rebuild

```sh
export OPENROUTER_KEY_FILE=...              # only for regenerating assets; never stored in the project
.venv/bin/python src/gen_round2.py          # clay cast + both scores (skips what exists)
.venv/bin/python src/gen_round3.py          # v2 poses: alice typing/asleep, bob approve/phone, the burglar
.venv/bin/python src/voice.py               # records any line in src/script.py without a take (Fish S3)
.venv/bin/python src/qa.py <ids…>           # transcribe takes back and compare against the script
.venv/bin/python src/prep.py                # chroma key + register clay poses → build/keyed
.venv/bin/python src/music_edit.py          # bar-grid edit of scores A and B → build/music.npy
.venv/bin/python src/voice_track.py         # place lines → build/voice.npy + lipsync.npy
.venv/bin/python src/mix.py                 # synthesized SFX + ducked score + voice → build/mix.wav
.venv/bin/python src/render.py film --workers 14     # → build/picture.mp4 (parallel piped segments)
ffmpeg -i build/picture.mp4 -i build/mix.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest out/tint_explainer.mp4
```

Inspect frames with `src/render.py still <t>…`, or `src/render.py times <name> <t>…` for a contact sheet. Every beat in `src/film.py` is tied to a narration word (`timeline.wt`), so re-recording a line moves its visuals with it. To redo part of the picture, delete the affected `build/segs/seg_NNN.mp4` (6 s each) and run `render.py film` again; it only renders missing segments.

## Music edit

- **A** "Curious Horizons" (95.7 BPM) plays bars 0–49 under the prologue and the idea, and fades as the week begins.
- **B** (100 BPM) is edited as bars 0–40, 8–40, 40–48 and 56–72:
  - its drop lands on "But wait" (the DAG aside);
  - its ending lands on the last agent line.
- **A** returns for bars 43–72 on the "three months later" card:
  - the breakdown lands just before "here's the honest part";
  - the final chord lands on the end card.

## Credits and sources

- **Narration:** Fish Audio S3 Pro (`fish-audio/s3-pro:free`, voice "Curious Storyteller") via OpenRouter. QA transcription used `fish-audio/transcribe-2-pro:free`.
- **Score:** two original tracks generated with Google Lyria (`google/lyria-4`) via OpenRouter, re-edited on their bar grids.
- **Clay cast and set:** generated with `google/gemini-nano-banana-3`. Poses are edited from each character's base image so identity stays consistent; they're keyed and registered locally.
- **Sound effects:** all synthesized in `src/mix.py`. No samples.
- **Type:** Inter and JetBrains Mono.

## Notes

- Terminal output, key ids and secret values on screen are illustrative. They mirror what the `tint` prototype prints. No real credentials appear.
- The quorum, DAG and offboarding scenes simplify for clarity. For the exact rules (tiers, eligibility, remove-wins voiding, tainted and missing epochs), see [ARCHITECTURE.md](../ARCHITECTURE.md).

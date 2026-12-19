# tint — explainer film

`out/tint_explainer.mp4` is 1920×1080, 60p, H.264 (Rec.709 tags) with AAC 256k audio. It runs 3:06.8 (11,209 frames) and is mastered at −14.0 LUFS integrated, −1.4 dBTP.

The film is a mixed-media explainer: the people are claymation (12 fps stop-motion boil with lip-sync) and the system is drawn as diagrams. It follows one visual rule: **color means you can open it; frosted gray means you hold it but can't.**

## Rebuild

```sh
export OPENROUTER_KEY_FILE=...           # only for regenerating assets
.venv/bin/python src/gen_round2.py       # clay cast + score (already generated in assets/)
.venv/bin/python src/script.py           # narration lines → assets/voice/lines (Fish S3 via OpenRouter)
.venv/bin/python src/prep.py             # chroma key + register clay poses → build/keyed
.venv/bin/python src/music_edit.py       # bar-grid edit of the score → build/music.npy
.venv/bin/python src/voice_track.py      # place lines → build/voice.npy + lipsync.npy
.venv/bin/python src/mix.py              # synthesized SFX + ducked score + voice → build/mix.wav
.venv/bin/python src/render.py film --workers 12   # → build/picture.mp4 (parallel piped segments)
ffmpeg -i build/picture.mp4 -i build/mix.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest out/tint_explainer.mp4
```

Inspect frames with `src/render.py still <t>…` or `src/render.py times <name> <t>…`, which writes a contact sheet. Every beat in `src/film.py` is tied to a narration word (`timeline.wt`), so re-recording a line moves its visuals with it.

To redo part of the picture, delete the affected `build/segs/seg_NNN.mp4` files (6 s each) and run `render.py film` again. It only renders missing segments.

## Credits and sources

- **Narration:** Fish Audio S3 Pro (`fish-audio/s3-pro:free`, voice "Curious Storyteller") via OpenRouter. QA transcription used `fish-audio/transcribe-2-pro:free`.
- **Score:** "Curious Horizons", generated with Google Lyria (`google/lyria-4`) via OpenRouter, then re-edited on its bar grid so the breakdown lands on "But here's the honest part".
- **Clay cast and set:** generated with `google/gemini-nano-banana-3`, keyed and posed locally.
- **Sound effects:** all synthesized in `src/mix.py`. No samples.
- **Type:** Inter and JetBrains Mono.
- **Cost:** $1.36 of OpenRouter usage across 66 generations (`assets/ledger.jsonl`). Narration and transcription were free.

## Notes

- Terminal output, key IDs and secret values on screen are illustrative and mirror what the `tint` prototype prints. No real credentials appear.
- **Pacing review** (`tempo.py`): the quiet passages it flagged are 88–101 s (X-Wing), 131–145 s (agent terminal) and 147–158 s (offboarding). These are narration-led diagram holds, where small elements move but the frame stays mostly still.
  - 27.6–29 s and 48.7–50 s are kept on purpose as breaths between lines.
  - The "places" opening was tightened: the key now wanders a looping route on "the long way round".

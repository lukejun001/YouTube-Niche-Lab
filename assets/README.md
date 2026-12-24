# YouTube assets

> **Video rendering was paused at the user's request (2026-12-19).** Since then the user asked for the micro-history test to be finished, re-rendered with synced text, and improved (2026-12-20), so micro-history is the one episode being rendered; on 2026-12-21/22 it was rebuilt from scratch as v3, a ray-traced 3D film. The lab otherwise produces complete written niche ideas. Nothing here was deleted.

Production assets for the lab's candidate channel concepts. **Everything here comes before demand validation.** No YouTube scouting results exist yet, so these are built from the curated premises in `niche_lab/concepts.py`, not from measured demand.

## Index

| Concept | Status | Start here |
|---|---|---|
| [`micro-history`](micro-history/): One object's journey through history | **v9: "The Ice King"** (3:11, script and sound finished, pictures not rendered yet): the recordings of v8 with a sound measured against five Fern videos: a calmer melody, less boom and hardness, music further below the voice, peaks left alone, stereo ([what was measured](_research/fern-pacing.md)). v8 recorded the Ming-3.0-TTS voices of v7 again without glitches (v7 had a hum under the voice, chopped first sounds, crackling backgrounds and a cut-off ending). Two or three sentences are read in one go and nothing is stretched. Before them, v6 (3:05) set the speed line by line ([measured on Fern](_research/fern-pacing.md)). Paced after a study of [how Fern uses silence](_research/fern-pacing.md). One narrator, three quoted voices ([who speaks when](micro-history/out/voices.txt)), 14 moments where the pictures tell the story alone, a melting time lapse; built by [`build_v9.py`](micro-history/build_v9.py), [`build_v8.py`](micro-history/build_v8.py) and [`build_v7.py`](micro-history/build_v7.py) on top of [`build_v6.py`](micro-history/build_v6.py), rendered on a Mac with one command: [RENDER-ON-MAC.md](RENDER-ON-MAC.md). **v3** (2:43, finished 2026-12-22): [`out/ice-king-v3.mp4`](micro-history/out/ice-king-v3.mp4), built by [`build_v3.py`](micro-history/build_v3.py). Ray-traced 3D sets with people in period clothes ([`sets.py`](micro-history/sets.py)), 50 shots from 37 camera moves plus an archive photo, a new narrator voice, a composed score and recorded sound effects. **v4** (3:05, [rendered on the Mac](https://github.com/lukejun001/YouTube-Niche-Lab/releases/tag/ice-king-v4)) is the same film with new Qwen3 voices, one per part, to compare them, built by [`build_v4.py`](micro-history/build_v4.py). **v2** (1:50) is kept untouched as [`out/video.mp4`](micro-history/out/video.mp4), with its script in `episode-v2.json` | [`sources.md`](micro-history/sources.md) |
| [`visual-riddles`](visual-riddles/README.md): Physics prediction puzzles | **Full pilot rendered**: video, thumbnails, captions, metadata, script, channel brief | [`visual-riddles/out/video.mp4`](visual-riddles/out/video.mp4), [`metadata.md`](visual-riddles/out/metadata.md) |
| other 22 concepts | not started | copy one of the above, see the kit README |

## Research

- [Fern shot by shot](_research/fern-deep.md): motion, shot-type mix, text density and sound bed in three Fern videos (downloaded, measured, deleted), compared with our micro-history test, with concrete targets for the kit
- [How Fern times cuts and text against the voice](_research/fern-sync.md): word-level timing of cuts and on-screen text in the same five videos (downloaded, measured, deleted); the kit's sync defaults come from it
- [Fern's style, measured](_research/fern-style.md): five Fern videos run through the lab's download-analyze-delete tool (pacing, loudness, narration speed, shot types), and how the kit maps to each element
- [How strong explainer channels make their videos](_research/creator-methods.md): Primer, 3Blue1Brown, Kurzgesagt and Sebastian Lague, plus 7 new asset methods ranked by value for effort
- [`_voice-samples/`](_voice-samples/): Kokoro voice candidates reading the same line

## The kit

[`_kit/`](_kit/README.md) makes a YouTube video from scratch with one command, using free local tools (Python, Pillow, NumPy, OpenCV, FFmpeg, Chatterbox or Kokoro TTS, Blender):

```powershell
python assets/_kit/render.py assets/micro-history
```

Script and metadata live in each concept's `episode.json`. Its visuals live in that concept's `scenes.py`, in shot lists for documentary episodes, or in `sets.py` for 3D films. Rendered media (`out/*.mp4`, `*.wav`, stills, 3D frames) and downloaded models are git-ignored; all of it can be rebuilt.

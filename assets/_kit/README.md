# Video kit: one command from script to finished video

`render.py` turns an episode folder into everything you need to upload: an MP4 with voice, music and sound effects, captions, thumbnails, title/description/tags/chapters, and a script with a shot list. It is all local and free. Blender ray traces the 3D sets and people, Pillow + NumPy add type, light effects and grading, Chatterbox (or Kokoro) reads the script, a score is composed from recorded instruments, sound effects come from real recordings, and FFmpeg encodes. No paid APIs, no YouTube calls.

```powershell
python assets/_kit/render.py assets/micro-history --stills
```

```powershell
python assets/_kit/render.py assets/micro-history
```

| Flag | What it does |
|---|---|
| *(none)* | Full render: `out/video.mp4`, or the name in `"file"` (30 fps) |
| `--workers 3` | 3D films: how many shots to render at once. Finished shots are kept in `out/parts/` and only redone when something in them changed. Editing `film.py`, `warp.py` or the episode's `scenes.py` changes every shot |
| `--mix` | Only the voice, timing and sound: writes `out/mix.wav` and the layers in `out/stems.npz` |
| `pack.py <episode>` | A separate script: after `--mix`, packs timing, sound, 3D views and drawn lettering so another computer renders the film with `bash render.sh` ([how](../RENDER-ON-MAC.md)) |
| `--rebalance` | Set the levels again from the saved layers, in seconds (after changing `"mix"` in the episode) |
| `--stills` | Fast review PNGs in `out/stills/` (one per shot for documentary scenes), plus docs and thumbnails |
| `--preview` | Half-size, 15 fps draft `out/preview.mp4` |
| `--engine qwen\|chatterbox\|kokoro\|windows` | Voice engine (default from `episode.json`) |
| `--voice bm_lewis` | Kokoro voice (`am_michael`, `am_onyx`, `bm_george`, `bm_lewis`, ...) or a Windows voice name |
| `--no-tts` | Silent placeholders, timed at ~2.6 words/s |

## Three ways to build an episode

1. **3D film** (`micro-history` v3, the best-looking one): ray-traced sets with people in period clothes, camera moves, and shots cut to the spoken words. See *3D films*.
2. **Custom scenes** (`visual-riddles`): `scenes.py` draws everything; good for simulations.
3. **Documentary shots** (`micro-history` v2): scenes of `"type": "docu"` hold a list of shots, and `scenes.py` is a few lines that import `docu`. Shot types: `title`, `bigtext`, `map`, `evidence`, `timeline`, `icons`, `corkboard`, `callout`, `plate` (Blender), `photo`, `footage`. Each shot starts at a sentence of the narration (`"at": 3` = sentence 3), or on a spoken word (`"on": "Favorite"`, see Sync), so cuts follow the voice. Every frame gets a finishing pass: camera drift, colour grade, vignette and grain. Set `"frame": [1920, 960]` for a cinematic 2:1 frame. The style reference is [`../_research/fern-style.md`](../_research/fern-style.md).

## Voice

- **Ming-3.0-TTS 0.5B** (newest narrator; model MIT, program [audio.cpp](https://github.com/0xShug0/audio.cpp) Apache 2.0): rated far more natural than Qwen3-TTS by listeners (1175 against 929 on [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/provider-voice), December 2026). `ming.py` reads short passages of two or three sentences in one go, so tone, speed and loudness carry over; whole scenes are too long for the model, which then leaves out phrases. A new passage starts where the film pauses for its pictures. Nothing is stretched: speed and pauses inside a sentence are the voice's own, only the gaps between lines come from the script (`pace`, `within` and `syllables` are for Qwen). Takes with wrong words, noise or a chopped first sound are passed over ([`clean.py`](clean.py)), and so are jumps in speed or pitch from one sentence to the next ([`flow.py`](flow.py)). Don't let the model continue from its own recordings (`voice_ref` with `reference_text`): 165 of 190 such takes had a hum or a chopped start, against 1 of 40 read on their own, and the hum grows from line to line. Use it as the narrator and for quoted people: `"voice": {"engine": "qwen", "narrator": {"engine": "ming", "name": "UK_George", "seeds": [11, 23]}, "speakers": {"tudor": {"engine": "ming", "name": "US_James"}, "thoreau": {"engine": "ming", "design": "An American man in his late twenties with a soft voice."}}}`. Other English voices: `UK_Charlotte`, `US_James`, `US_Emma`. It runs on the processor, about 6 s of work per second of speech; the Vulkan version stopped after 0.3 s on Intel Iris Xe. Files, in `_kit/.speech/ming/` (git-ignored):
  - `bin/` from [audio.cpp v0.9.9](https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.9), `audio-v0.9.9-bin-windows-x64-vulkan-portable.zip` (`99e8a05111441e504b9c3df7a4f8c4a3d79abc3fd2c4ea14e50d09e11718295f`)
  - Documentary sound (v9): `"tone": "documentary"` in `"voice"` picks the filter matched to Fern's narrators, `"melody": 0.6` on a part keeps 60% of its up and down ([`melody.py`](melody.py)). In `"mix"`: `"clear"` is the least distance between voice and background while someone speaks (dB), `"width"` opens everything but the voice to stereo, `"lufs"` sets the loudness.
  - `ming-3.0-tts-0.5b-bf16.gguf`, 3 GB, from [its GGUF page](https://huggingface.co/audio-cpp/Ming-3.0-TTS-0.5B-GGUF) (`43f108a4e6bb54af13071d0cb345a094e0b011b3b8318d8fb2c61753733f5312`)
- **Qwen3-TTS 1.7B** (model Apache 2.0, program [speech.cpp](https://github.com/nyosegawa/speech.cpp) MIT): runs on the graphics chip, about 2-3 s of work per second of speech. `qwen.py` speaks a whole scene in one take from several seeds, reads every take back, drops the ones with stutters, added words or pauses in the wrong place, and only then stretches the pauses between sentences. Set it with `"voice": {"engine": "qwen", "name": "aiden", "instructions": "Low, calm, intimate documentary narration...", "seeds": [11, 23, 37]}`; a scene can override it with its own `"voice"`. English speakers: `aiden`, `ryan`. Goes in `_kit/.speech/` (git-ignored, 1.9 GB; check the SHA-256 of both):
  - `bin/`: unpack `speech-0.20.0-windows-x64-vulkan.zip` from the v0.20.0 release (`cf375bfb105aa46ec982c041cd03826d7ff8aff98e31d2cc5cb103bafa3f30c2`)
  - `models/Qwen3-TTS-12Hz-1.7B-CustomVoice-Q6_K.gguf` from [sakasegawa's GGUF page](https://huggingface.co/sakasegawa/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF) (`c4f49f4a1d2e15f5649a1e2f6af95e359f97088313a0c832a9d894f9aac44c51`)
- **Chatterbox** (MIT licence): runs locally in its own environment (`_kit/.venv-tts`). The narrator is not a real person: `narrator.py` blends two speakers of the [VCTK corpus](https://datashare.ed.ac.uk/handle/10283/3443), whose readers recorded it for speech technology. VCTK is CC BY 4.0, so **the video description must credit it**. The current blend ("harbour", 60% p326 + 40% p254) won an audition of 11 on pitch range and clear words. Don't clone narrators or creators who haven't agreed, and leave Chatterbox's inaudible AI watermark in. Set per scene: `"read": [{"text", "say", "pause", "seed", "cfg", "ex"}]`, one entry per sentence. A line takes about a minute on this PC.
- **`takes.py`** listens back to every spoken line and flags wrong words, rushed or dragging pace and cut-offs. Give a flagged line another `"seed"` (lower `"cfg"` = slower) and only that line is spoken again: `python assets/_kit/takes.py assets/micro-history`
- **`retake.py --fix 4`** does that by itself: it listens to every line, records flagged ones again (up to 4 rounds) and keeps the best take of each in `<episode>/takes.json`. A line that never passes usually needs other words, not another take: `python assets/_kit/retake.py assets/micro-history --fix 4`
- **Kokoro** (fast): natural neural TTS that runs locally (Kokoro-82M, Apache-2.0). It speaks one sentence at a time with breath pauses, and those sentence timings drive the shot cuts. Set it in `episode.json` with `"voice": {"engine": "kokoro", "name": "bm_lewis", "speed": 1.05, "pause": 0.24}`. Model files go in `_kit/models/` (git-ignored):
  - `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0)
  - `pip install kokoro-onnx soundfile`
- **Your own voice:** save `<episode>/voice/<scene_id>.wav` and it replaces that scene's TTS line. Timing adapts, and with the speech model installed (see Sync) cuts and captions follow your actual words. A human read is still the best option for launch.
- **Windows voice:** `"engine": "windows"` uses the built-in robotic voice.

## Photos, footage and where they come from

- **`photo` shots** take a picture from `<episode>/media/` and move a camera over it: `"move": {"from": [cx, cy, zoom], "to": [...]}` (default: a slow push), `"focus": [x0, y0, x1, y1]` for a subject that drifts slightly faster than the background (a 2.5D feel), `"crop"` for scan borders, and `"style": "print"` for a mounted print on a dark table. Archive pictures from a later period should carry `"label": "Later photograph"`.
- **`footage` shots** play a clip from `media/` (`"in"`, `"speed"`). The kit's own mix replaces the clip's sound.
- **`source.py`** finds and logs media. `search` looks in Wikimedia Commons (directly, or through Openverse when Commons search is busy), the Library of Congress, NASA and Openverse, and keeps only public domain, CC0, CC BY and CC BY-SA. `get` downloads one result and records its licence and credit in `media/sources.json`. `clip` trims a fair-use clip: it needs a stated purpose (what the video says *about* the footage), is capped at 15 s, and stays uncleared until `approve`.
- **The renderer refuses to hide a problem:** any photo or clip without a cleared entry is stamped **NOT CLEARED** on screen, and the credits go into the description (`{credits}` in `metadata.description`).
- Fair use is decided case by case, not by clip length, and Content ID can claim a video either way. The log is there so every clip has a reason a person signed off on. It is not legal advice.

## Punch-ins

Any shot can take `"punch": ["word", ...]`: on each word the frame cuts about 22% tighter (`"punch_zoom"`), with a soft swish. It reads as a cut, and the script check counts it as one. Fern's median shot is about 1.2 s (measured frame by frame, [`fern-deep.md`](../_research/fern-deep.md)). Punch-ins get close to that without needing twice as many pictures.

## Sound

**Films** (`"music": {"style": "score"}`): `score.py` composes a mood per scene (`mystery`, `voyage`, `low`, `idea`, `warm`, `voyage2`, `ending`) from recorded piano, strings and drones. `SOUND` in `scenes.py` gives each shot or set its beds (`"bed": [(recording, level)]`) and single sounds (`"hit": [(seconds, recording, level, from, length)]`) by catalogue id. Set `KIT_KEEP_SOUNDS=1` while iterating so recordings aren't streamed again, and clear `sounds/cache/` when done.

**Everything below is the documentary-shot mix.**

The music bed is kept light and broadband (pads in the mid range, a slowly swelling "air" layer, little sub-bass), because the reference channel's beds sit 5-15 dB under the voice and are mostly not bass. Keep `music.level` around 0.12. Every cut gets a soft swish. A title's boom lands on its accent word, and paper, pins, map pings, a shutter and stamps follow what appears on screen, when it appears. Each effect gets a little room reverb. Per scene, `"ambience": "wind" | "sea" | "room"` adds a quiet bed under everything (`"ambience_level"` scales it). Per shot, `"drop": true` makes the music fall away for the 0.8 s before the shot and come back on it with an impact; `"lift": true` swells into it with a riser. Use drops for the two or three lines that must land.

### Real recorded sounds (`sounds.py`)

Effects and ambience come from real recordings when the sound database has them, and fall back to the synthesized versions otherwise (`KIT_SYNTH_SFX=1` forces synthesized). The source is the free [Sonniss GDC Game Audio Bundles](https://sonniss.com/gameaudiogdc) (2015-2026): monetized videos allowed, no credit needed; the licence forbids reselling the sounds as sound effects and using them for AI training. `catalog` reads only the file list of every official zip into `sounds/sounds.db` (7,492 recordings, 240 GB, in a 5 MB file). `pull` indexes the best-named candidates per kind: it downloads each file once (range requests, CRC-checked), measures it, splits multi-take files into takes, stores only the numbers and deletes the audio. Nothing is kept on this computer: a render streams the takes it uses into `sounds/cache/` and clears it after the mix. Sources, in order: the cache, the private parked copy (if set up), then the Sonniss zip itself. To park copies online (so the kit no longer depends on Sonniss keeping its links): set up an rclone remote (the user chose a free MEGA account), then `python assets/_kit/sounds.py park --remote mega:video-kit-sounds`; the remote must stay private, because the licence forbids redistributing the sounds. Each repeated cue uses the next take, so ten swishes don't sound like one. Kinds: whoosh, impact, riser, paper, pin, ping, type, shutter, stamp, tick, and beds for wind, sea, room, ship, crowd, rain and fire (`"ambience": "ship"` and so on), plus ice, wood and footsteps for searching. Review with `sheet <kind>` (spectrograms) and drop bad takes with `reject <id> --why ...`. BigSoundBank (CC0) is a good manual source too, but its robots.txt forbids automated downloads of its audio, so the tool doesn't fetch from it.

## Pacing: when the voice stops and the pictures talk

What Fern does and how it was measured: [`fern-pacing.md`](../_research/fern-pacing.md). `micro-history/build_v5.py` is the worked example.

- **On a script line**, `"hold": {"len": 2.4, "kind": "answer", "dip": 0.4}` silences the narrator after that line. Write the line *up to* the event and let the picture finish it. `kind` sets what the sound does: `answer` (it falls away for `dip` seconds, then takes over), `montage`, `reveal` (rises), `hush` (music gone, the place stays), and on the scene `"open"` / `"close"` for its first and last seconds.
- **On a shot**, `"after": 3, "wait": 0.2` starts it 0.2 s after line 3 has ended. What happens in it: `"loud": [[second, recording, level, from, length]]` (level 1 = the voice at its loudest), `"light": [[second, gain], ...]`, `"flash": [seconds]`, `"shake": [[second, pixels, length]]`, `"roll": [degrees, seconds]`.
- **`"by": "tudor"`** on a line has a quotation read by that entry of the voice's `"speakers"`. The narrator still speaks the whole scene in one take.
- **`"voice": {"run_on": true}`** shortens the breaths *inside* sentences (only silence is taken out). A line's `"breath": 0.4` keeps them where a list should land item by item.
- **`"voice": {"run_on": "natural", "breaths": 2.2}`** is the newer way: the voice's own pauses decide where, a few of them become real breaths of uneven length (about `breaths` in 100 words, never more than about 19 words without one), the rest close up. With it and `"syllables"`, phrases also start quickly and figures take longer. `"..."` in the spoken text (`say`) is a hesitation before the words that matter.
- **`"pace": 1.15`** on a line has it read faster than the narrator's normal speed, `0.8` slower; `"within": {"behind bars.": 0.75}` slows only those words. Needs the normal speed in the voice, `"syllables": 4.9` (a second). The voice is measured line by line and corrected without changing its pitch (`pace.py`); a slow line it already reads slowly is left alone. `micro-history/build_v6.py` is the worked example.
- **`"mix": {"action": 7}`** is how many dB the moments where something happens get on top; reveals and quiet moments are not touched.
- **A set can change along the camera move:** `animate(name, u)` in `sets.py` (the melting ice, `quay_lapse`).
- **Every mix is checked** against Fern's ranges: `out/pacing.md`, or again with `python assets/_kit/pacing.py assets/micro-history`.

## Script check

`python assets/_kit/script_check.py <episode>` writes `out/script-check.md`. It checks the hook (a short, concrete first sentence), the promise (a question or turn in the first 20 s), the payoff (the ending answers the opening), long sentences, specifics per minute, numbers missing from `sources.md`, pace against Fern (146-191 words a minute), shot rhythm (median 1.2-2.2 s, about one shot per sentence) and how many shots are text cards.

## Sync: text that lands on the spoken word

With `pip install onnx-asr`, every render listens back to its own voice track with a local speech model (NVIDIA Parakeet, read from the Hugging Face cache) and times every script word to about 0.08 s. Then:

- **Captions** show exactly while their words are spoken (before this they were spread by letter count and drifted up to 1 s).
- **`"on": "word"`** starts a shot on that spoken word instead of a guessed point in a sentence. `"at"` still says which sentence to search from, so `{"at": 6, "on": "Favorite"}` means the word "Favorite" in or after sentence 6. Shots and labels come in `"lead"` seconds before their word (default 0.3 s), and the accent word of a `bigtext` comes in `"accent_lead"` seconds early (0.1 s). Both defaults were measured on Fern; see [`../_research/fern-sync.md`](../_research/fern-sync.md). Anchor a shot to the first word of the phrase that introduces it.
- **The [accent] word of a `bigtext`** pops in when it is said, even if the rest of the line is already up. Corkboard items, map pins and labels take their own `"on"` too.
- **`out/sync.md`**: every on-screen word, when it appears, when it is spoken and the difference. It flags text more than `sync.text_early` (1.0 s) before its word or `sync.text_late` (0.25 s) after it, words on screen that the voice never says ("DIDN'T" when the voice says "did not"), titles that sit half-finished for more than `sync.max_wait` (1.2 s), and shots shorter than `sync.min_shot` (0.8 s).
- **`python assets/_kit/sync.py <episode>`** checks the *finished* video independently: it transcribes `out/video.mp4` again (music included), and compares it with `captions.srt` and the shot times in `timeline.json`. It writes `out/sync-final.md` and exits with status 1 on any miss, so it can gate a release.

Without the speech model everything still renders, but on sentence timing only, and the check is skipped with a warning.

## 3D films

| File | What it does |
|---|---|
| `<episode>/sets.py` | The sets (`set_dock`, `set_cell`, ...), lights, and `SHOTS`: camera start and end, lens, f-stop, number of `keys` |
| `stage.py` | Builds a set in Blender and ray traces a few key views of each camera move, each with a depth map |
| `warp.py` | Turns those key views into a smooth 30 fps move using the depth, then adds fog, snow, dust and glow. This is what makes ray tracing possible on this PC: 4 views instead of 120 frames |
| `film.py` | Puts type, labels pinned to 3D points, routes, photos and the grade on top |
| `figures.py` | The people: MakeHuman bodies (CC0) with modelled hats, coats, aprons and turbans, saved to `figures/people.blend`. `--update barman` rebuilds one |
| `<episode>/scenes.py` | Fog, dust and glow per set, and the `SOUND` table |

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b -P assets/_kit/stage.py -- --sets assets/micro-history/sets.py --out assets/micro-history/shots3d --shot quay_wide --scale 0.67 --samples 24
```

A view takes 25-45 s here; finished views are skipped, so it can be stopped and restarted. `--test --scale 0.35 --samples 16` gives a quick look in about 10 s. Lessons that cost time:

- Keep neighbouring key views within about 200 px of parallax. Close-ups with a moving foreground need 5-7 `keys`; too few leaves scraps around edges.
- Check that the camera path doesn't pass through a person.
- After changing a set or a shot's `keys`, delete that shot's folder in `shots3d/` first, or the old views are reused.

`blender_plates.py` (simple untextured dioramas) is the older v2 method.

## Maps

`data/ne_110m_admin_0_countries.geojson` (Natural Earth, public domain) feeds the `map` shot: camera moves, country fills by ISO code, pins with reticles, boxed labels, animated dotted routes and parallels (such as the equator).

## What one render produces (`<episode>/out/`)

| File | Use |
|---|---|
| `video.mp4` | Upload this. H.264 + AAC, -14 LUFS (two-pass, compressed and limited), or what `"lufs"` in `"mix"` says |
| `captions.srt` | Upload as English subtitles (timed per word when the speech model is installed) |
| `sync.md` | On-screen words against the moment they are spoken |
| `thumbnail-*.png` / `.jpg` | 1280x720 thumbnails |
| `metadata.md` | Titles, description with chapters from real timings, tags, pinned comment, upload settings, checklist |
| `script.md`, `timeline.json` | Script with timestamps; scene timings |
| `mix.wav`, `voice/` | Final audio mix; cached voice lines (re-spoken only when text, voice or speed change) |

## Custom `scenes.py` hooks

`plan(scene, voice_seconds) -> (duration, voice_at)`, `frame(scene, t, duration, canvas)`, and optionally `sfx(scene, duration)` (`tick`, `go`, `ding`, `pop`, `whoosh`, `swish`, `boom`), `background(scene, canvas)`, `post(scene, t, duration, image)`, `shot_times(scene, duration)` and `thumbnail(name, canvas)`. Music: `"music": {"style": "dark"}` for a tense documentary bed; leave `style` out for the light default.

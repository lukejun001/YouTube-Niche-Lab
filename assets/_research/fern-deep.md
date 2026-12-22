# Fern, measured shot by shot: motion, shot types, text density, sound

Measured on 2026-12-20 on three of the five Fern videos from [fern-style.md](fern-style.md):

- TlioXObelHU (a behind-the-scenes video about the channel itself)
- xV82vkJ5Pjw (fast food in Africa)
- 03PJMQ5b2PE (a heist story)

I used the lab analyzer's downloader with this rights basis: *Style research approved by the user: download, measure shot types, motion, text and sound layers, delete; no redistribution.* Every download was deleted after measuring (`media_deleted: true` for all three). The script is [`fern_deep_study.py`](fern_deep_study.py), and the aggregate numbers are in [`fern-deep.json`](fern-deep.json). No frames, transcripts or per-shot data were kept. I looked at the contact sheets myself and then deleted them.

## Method and how well each measure held up

Each measure was first run on our own `micro-history/out/video-before-sync.mp4`, where the right answers are known.

| Measure | How | Check on our video | Use it? |
|---|---|---|---|
| **Cuts** | Peaks of FFmpeg's per-frame scene score. The analyzer's fixed 0.3 threshold misses cuts between two dark shots | Found 21 of 22 cuts with no false ones (the fixed threshold found 5). The miss was a change between two text cards on the same dark background | Yes. It finds 9–27% more cuts in Fern than the analyzer did |
| **Camera move** | 4x4 block phase correlation on 320x180 frames at 5 fps, fitted to a pan and zoom model; in % of frame width per second | Map zooms: about 15 %/s. Slowly drifting cards: about 0.2–0.6 %/s. Matches what the shots do | Yes |
| **Object motion** | Leftover block movement after the camera model is removed, plus the pixel difference once the frame is shifted back | 3D plates and moving maps scored high, flat cards low. The dark, foggy ship plate read as static | Yes, roughly. Dark, low-contrast motion is undercounted |
| **Text on screen** | Windows' built-in OCR at 2 fps, counting real words per shot | 77% of shots with text, matching that text-heavy video | Yes. A few words on 3D props and logos also get counted |
| **Shot type** | A cheap guess from the features, then my own labels for 40 evenly spread shots per video | The cheap guess agreed with my labels 58–83% of the time on coarse groups | The labels are the result. The cheap guess alone is not good enough |
| **Music and ambience bed** | Level in pauses of 0.3 s or more, against the voice (full band and 200–5,000 Hz), plus spectral flatness and the low-frequency share of pause sound | Our bed came out as a loud, tonal bass drone (flatness 0.002, 90% of energy under 200 Hz), which is what the kit's dark bed is | Yes |
| **Sound effects** | Tried: onsets in a high band (> 5 kHz) and a low band (< 150 Hz), compared with cut times against random times | On a synthetic mix with known effects, the low band found booms placed on cuts (26% of cuts vs 5% of random times). But on our real mastered mix it found 0 of 6 known booms: the music's own pulse covers them. The high band could not tell effects from the narrator's "s" and "t" sounds | **No.** Numbers are in the JSON for completeness only |

## Results

| | TlioXObelHU | xV82vkJ5Pjw | 03PJMQ5b2PE | **Our micro-history (before sync)** |
|---|---|---|---|---|
| Length | 12:52 | 15:17 | 21:24 | 1:18 |
| Shots (new detector) | 376 | 445 | 509 | 22 |
| Median shot | 1.18 s | 1.20 s | 1.24 s | about 3.4 s |
| Runtime in **static** shots | 23% | 7% | 8% | **31%** |
| Runtime with the **camera moving** | 74% | 89% | 90% | 69% |
| Median camera speed | 2.4 %/s | 2.4 %/s | 3.2 %/s | **0.95 %/s** |
| Runtime with **things moving in the frame** | 67% | 75% | 65% | **32%** |
| Shots with **any text** | 42% | 37% | 20% | **77%** |
| Shots with 3+ words | 28% | 20% | 11% | 73% |
| Words on screen when there are any (median) | 4 | 4 | 3 | 5 |
| Pause sound, speech band, vs the voice | -17.6 dB | -19.6 dB | -8.1 dB | -11.7 dB |
| Pause sound, full band, vs the voice | -15.6 dB | -11.8 dB | -4.7 dB | **+2.3 dB** |
| Pauses with sound (never dead silence) | 91% | 94% | 98% | 100% |
| Pause sound flatness (0 = pure tone, 1 = noise) | 0.07 | 0.15 | 0.27 | **0.002** |
| Share of pause sound under 200 Hz | 35% | 50% | 32% | **90%** |

**Shot types**, from my labels on 40 evenly spread shots per video. The share of shots is more reliable than the runtime-weighted share, because a few long shots dominate the runtime weighting.

| | TlioXObelHU | xV82vkJ5Pjw | 03PJMQ5b2PE |
|---|---|---|---|
| 3D render (Fern's own CG scenes, characters, props) | 38% | 17% | **70%** |
| Live footage (stock, archive, news, clips) | 15% | **60%** | 10% |
| 2D motion graphics (icons, timelines, pixel art) | 17% | 0% | 0% |
| Map | 5% | 12% | 5% |
| Archive photo | 0% | 0% | 7% |
| Screenshot or UI (YouTube, sponsor app, web page) | 17% | 5% | 5% |
| Document or article | 0% | 3% | 0% |
| Interview | 5% | 0% | 3% |

The mix depends on the topic:

- The heist story is mostly Fern's own CG.
- The fast-food video is mostly footage, with stylized maps.
- The video about the channel leans on 2D graphics and screenshots.

Sponsor segments account for most of the UI shots.

## What this means for our kit

**Targets**, taken from the Fern range above:

| Target | Fern | Us now |
|---|---|---|
| Median shot | about 1.2 s | about 3.4 s, roughly a third of Fern's cut rate |
| Static runtime | under 10–20% | 31% |
| Camera move | on most shots, at 2–3 % of frame width per second (a slow push or pan that you notice) | 0.95 %/s, a drift too slow to read as movement |
| Something moving inside the frame | on two thirds of the runtime: particles, smoke, characters, vehicles, map routes drawing, objects falling | 32% |
| Text | on 20–40% of shots, usually 3–4 words (a label, date or name, not a sentence) | on 77% of shots, more and longer. Text cards like "THE BUSINESS DID NOT" are used far more than Fern uses text |
| Shot-type mix for a history topic | about 60–70% "own visuals" (3D scenes, or for us Blender plus moving 2D maps and diagrams), 10–25% real footage or archive photos (public domain first, short and logged), about 10% maps, under 5% documents or screenshots | mostly text cards and simple maps |
| Sound bed | under the voice, not over it: pause sound 5–15 dB below the voice in full band | 2 dB *above* the voice in pauses |

**On the sound bed:** Fern's pause sound is broadband and noise-like (flatness 0.07–0.27, only 32–50% under 200 Hz). That suggests ambience, room tone, risers and effects as much as music. Our bed is a pure low drone. The kit needs:

- a quieter bed;
- an ambience or room-tone layer;
- less bass;
- probably more variety per scene.

**On sound effects:** they could not be measured reliably, so there's no evidence-based target for effects per minute or for hits on cuts. Judge those by ear.

## Limits

- **Small sample:** three videos, and shot types come from 40 labelled shots per video, so each type share is about ±10–15 points.
- **Dark motion:** motion in dark or foggy shots is undercounted. Camera speed is measured at 5 fps and doesn't see shake.
- **OCR noise:** OCR counts some words on props, logos and UI. Very small or stylized text is missed.
- **No separate layers:** the sound measures cover the mix as a whole. The music bed, ambience and effects are not separated, and the effect-detection attempt failed validation (see the method table).
- **No viewer judgment:** none of this measures how good the shots look or feel.

# Fern's style, measured

Five Fern videos were run through the lab's download-analyze-delete tool on 2026-12-19 (rights note: owner-authorized style research). Every download and every still was deleted afterwards; only measurements and notes remain in `ephemeral/analysis/<id>.json`. I reviewed 24 sampled stills per video by eye (all of them for two videos, half for three).

| Video | Length | Cuts/min | Median shot | First cut | Narration | Silence | Loudness | LRA |
|---|---|---|---|---|---|---|---|---|
| The Truth About fern | 12:52 | 24.6 | 1.2 s | 2.6 s | 191 wpm | 1.1% | -18.8 LUFS | 2.4 |
| Why Putin Is (Almost) Impossible to Kill | 14:58 | 16.0 | 1.9 s | 5.7 s | 150 wpm | 0.4% | -14.0 | 3.2 |
| Why McDonald's Avoids 1.4 Billion People | 15:17 | 26.6 | 1.3 s | 2.7 s | 162 wpm | 0.7% | -19.9 | 2.9 |
| NATO's Plan If Russia Attacks Tomorrow | 17:32 | 13.0 | 2.2 s | 1.4 s | 165 wpm | 0.3% | -17.6 | 2.7 |
| The Jewel Thieves Who Outsmarted the World | 21:24 | 18.7 | 1.7 s | 1.4 s | 157 wpm | 0.5% | -15.7 | 4.2 |

Frames came down at 854x428, so **Fern publishes at about 2:1 (cinematic widescreen)**, not 16:9.

## Who makes it

By the channel's own account it's a studio of about 100 people in Europe, run by the founders of the German channel Simplicissimus. A video takes roughly 500 to 1,000 hours, and goes from journalist to editor-in-chief (two passes) to fact-check. Narrators are real people on staff, and each video says the animations are made by humans. The camera-tracking software visible in "The Truth About fern" means some shots composite 3D into filmed footage.

## The grammar (what to copy)

**Pacing**
- A new shot every **1.2–2.2 s** (median), 13–27 cuts a minute. Nothing holds longer than a few seconds unless something is moving inside it.
- The first cut lands within **1.5–6 s**, and the opening shot is already cinematic.
- Narration is **150–190 words per minute** and nearly free of *silence* (under 1.1%), because the music bed never drops out. The voice itself is off for 11-19% of the time, and how Fern uses that is in [fern-pacing.md](fern-pacing.md).
- The audio is dense and compressed: **LRA 2–4 LU**, -14 to -20 LUFS.

**Shot types, in order of frequency**
1. **3D reconstructions:** stylised-realistic people, vehicles and rooms. Cinematic lighting, haze, shallow depth of field, low and top-down angles. Sometimes the characters are untextured grey "clay" figures in lit sets.
2. **Maps:** dark satellite or grey vector maps, or warm paper-texture maps, depending on the story. Flat country fills (teal versus red), boxed uppercase labels, flags, glowing pins, animated dotted routes, crosshair target reticles, faint `+` grid marks.
3. **Evidence cards:** a publication masthead, a headline and a quote, with **red or orange highlighter boxes sweeping over key phrases**. Text slides in with motion blur.
4. **Infographics:** icon arrays (one icon per unit), big numbers, price callouts in thin-line circles, and object turntables with inset callout boxes.
5. **Timelines:** a glowing line with nodes, or a vertical year ruler with the current year highlighted over footage.
6. **Investigation corkboard:** photos, tape labels, push-pins, red string, map scraps.
7. **Honesty labels:** a small "Abstract visualization" in the top-right corner of reconstructions, and full-screen disclaimer cards ("The following scenario is fictional") under a spotlight halo.
8. **Real footage:** archival photos and clips, interviews, and occasionally the host on camera against a dark curtain.

**Look**
- Grading is muted and cinematic: desaturated teal/grey for dark stories, cream/orange paper for lighter ones. Accents are used sparingly: one red, one teal, one warm highlight.
- Fonts are a clean geometric sans for labels, with serif mastheads on evidence cards.
- Every frame has depth: foreground blur, haze, vignette, slow camera drift. Nothing sits perfectly still.

## How our kit maps to it

| Fern element | Kit status |
|---|---|
| Human-sounding narration | **Done:** Kokoro neural voice (local, Apache-2.0), one sentence at a time with breath pauses. A real human read is still best |
| 2:1 frame, grade, grain, vignette, drift | **Built in `_kit/docu.py`** |
| Voice-driven fast cutting (a shot per sentence or half-sentence) | **Built:** sentence timings from the voice drive shot changes |
| Maps with fills, pins, routes, labels | **Built**, on public-domain Natural Earth outlines |
| Evidence cards with highlighter sweep | **Built.** Uses our own text with a cited source, never imitation newspaper mastheads |
| Timelines, icon arrays, corkboard, disclaimer, honesty label | **Built** |
| 3D reconstructions | **Partial:** Blender clay-diorama shots (the untextured-figure style Fern also uses). Fully textured realistic people need a modelling budget or a 3D artist |
| Archival footage and interviews | Not automatable. Licensed or public-domain archives, or your own interviews |

## Rules we keep that Fern also keeps

- Label reconstructions ("Abstract visualization") and hypotheticals (disclaimer card).
- Every factual claim on screen has a source in the episode's `sources.md`.
- Don't fabricate documents that look real: evidence cards quote real sources and name them.
- Don't clone a real narrator's voice; use our own or a licensed one.

## Cut and text timing against the narration

Measured word by word on 2026-12-20; full numbers in [fern-sync.md](fern-sync.md).
- Cuts fall in the breath before a phrase, a median of about 0.15 s before the first word, and about twice as often as chance at sentence starts. The usual rhythm is one shot per sentence.
- On-screen text arrives with its shot, about 0.2–0.6 s *before* the narrator says the word. It is rarely after the word.
- Only 15–50% of on-screen text words are narrated. The rest are silent labels, dates and sources.

## Deeper analysis

Shot by shot, in 3 of the videos; full numbers and limits in [fern-deep.md](fern-deep.md).

- **Shots:** median shot is about 1.2 s. Only 7–23% of runtime is static. The camera moves on 74–90% of runtime at about 2.4–3.2% of frame width per second, and something moves inside the frame on 65–75% of runtime. Our micro-history test: 31% static, 0.95%/s camera drift, 32% inner motion.
- **Text:** on only 20–42% of shots, usually 3–4 words. Ours: 77% of shots, often full phrases.
- **Shot types depend on the topic:** 70% of shots are Fern's own 3D in the heist story, 60% are footage in the fast-food video, and the channel-history video is mostly 3D plus 2D graphics and screenshots.
- **Sound:** pause sound sits 5–16 dB below the voice and is broadband (ambience and texture, not a pure tone). Ours is a bass drone 2 dB above the voice in pauses. Sound effects could not be measured reliably.


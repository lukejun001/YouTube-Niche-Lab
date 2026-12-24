# How Fern paces voice, silence and pictures

Measured on 2026-12-23 on the five kept Fern videos (see [fern-style.md](fern-style.md)) and on our own v4, with [`fern_pacing_study.py`](fern_pacing_study.py). Numbers: [`fern-pacing.json`](fern-pacing.json). I also looked at stills of every stretch of 1.6 s or more without a voice (about 45).

**This corrects an earlier claim.** fern-style.md says the narration is "nearly wall to wall", because it measured *silence*, and music fills Fern's gaps. The *voice* is off for 11-19% of the time.

## The three findings

**1. The voice sets up, stops, and the picture answers.** This is what "letting the visuals tell the story" is, concretely. The line before the gap leaves something open. The picture completes it. The next line goes on *after* the event and doesn't describe it.

| The voice says (paraphrased) | Then, with no voice | The voice goes on with |
|---|---|---|
| the attackers throw a grenade | 3.1 s: it turns in the air, explosion, the car drives out | what state the car is in |
| the question of the film: how does he protect himself? | 6.0 s: planes, train, explosion, fast cuts | what the video will cover |
| he prefers another way to travel | 4.6 s: a plane model rises out of the dark and becomes a real plane | where he is flying |
| people are still shopping late at night | 2.1 + 2.5 s: headlights in the dark, then the car comes through the glass | the cars have broken in |
| they made a big mistake | 2.1 s: a lighter, fire | what the mistake was |

**2. In those moments the sound takes over.** Under speech the music sits 5-16 dB below the voice. In action moments the sound rises to about 5-10 dB *above* the voice's usual level, with peaks 10-17 dB above it. Often it falls away first for about half a second (to 11-18 dB under), and then hits. Reveals and chapter changes are quieter (3-10 dB under) and rise towards the end.

**3. Between moments, sentences run on.** Fern says 8-14 words in a breath. Our v4 said 6, stopped, said 6, stopped. His pauses are also much less even.

## Numbers

| | Fern, five videos | Our v4 |
|---|---|---|
| Words in one breath (between pauses of 0.2 s or more), middle | 8-14 | **6** |
| ...longest tenth | 17-26 | **11** |
| Pause after a sentence, middle | 0.29-0.61 s | 0.51 s |
| ...shortest tenth to longest tenth | 0.10-0.19 to 0.66-1.54 s | **0.27 to 0.88 s** (too even) |
| Sentences that run straight into the next (under 0.2 s) | 11-25% | **6%** |
| Pauses of 0.5-1 s, a minute | 1.6-5.7 | **10.1** |
| Syllables a second while talking | 4.8-5.3 | **4.3** |
| First word, story openings | 1.2-4.1 s (one video at once) | 1.6 s |
| Longest moment without a voice | 2.4-17.3 s | **2.1 s** |
| Loudest sound in a moment against the voice (middle) | 0 to +6 dB | 0 dB |

**Most picture-led three minutes** of each video (gaps of 1.2 s or more). A short film is all story, so this is the fair comparison for us:

| | Moments | Share of the time | Longest |
|---|---|---|---|
| Putin, 0:00-3:00 | 13 | 18% | 6.0 s |
| Jewel thieves, 9:35-12:35 | 11 | 11% | 2.5 s |
| NATO, 0:40-3:40 | 4 | 12% | 17.3 s (title sequence) |
| The truth about fern, 2:40-5:40 | 5 | 8% | 5.2 s |
| McDonald's, 7:10-10:10 | 5 | 5% | 2.4 s |
| Our v4 | 5 | 5% | 2.0 s |

Over a whole video the share is only 3-7%. Explanations are told almost without gaps. The space goes to action, to a reveal, to the seconds after the opening question, and to chapter changes.

## Reading speed inside a video

Syllables a second for every stretch of 3 words or more between two pauses:

| | Slowest tenth | Middle | Fastest tenth | Short line (5-9 words) right before a moment |
|---|---|---|---|---|
| Jewel thieves | 3.6 | 4.8 | 5.8 | 0.73 of his normal speed |
| Putin | 3.2 | 5.0 | 6.2 | 1.06 |
| The truth about fern | 4.3 | 5.3 | 6.0 | 0.73 |
| NATO | 4.0 | 5.0 | 5.9 | 0.81 |
| McDonald's | 3.9 | 4.9 | 5.7 | 0.84 |
| Our v5 | 3.6 | 4.5 | **5.1** | 0.97 |
| Our v6, each line at a set speed | 3.2 | 4.4 | 5.4 | 0.63 (3 lines) |

Our voice varied too, but at random, and it never read anything fast. In four of the five videos the short lines before a moment are slower (3 to 16 such lines a video, so a tendency, not a law).

Asking the speech model for "very slow" or "quick" reading moves it little and unreliably (two scenes, two takes each: normal 5.3, 5.3, 4.5, 4.5; "quickly" 5.2, 6.0, 4.7, 4.4; "very slowly" 5.0, 5.4, 4.4, 4.4). So the kit measures each line and corrects it: [`pace.py`](../_kit/pace.py).

## Rhythm inside a sentence

About 13,000 words of the five videos (word times from the captions, gaps from the speech detector):

| | Fern | Our v5 | Our v6 |
|---|---|---|---|
| Real pauses (0.2 s or more) in the middle of a sentence, per 100 words | 0.5-5.2, middle 2.1 | 1.1 | 3.0 |
| Commas with an audible pause (0.12 s or more) | 14-59% | 20% | 30% |
| Length of the first word of a phrase, against the average | 0.82-0.96: he goes in quickly | 0.95 | 0.81 |
| Length of the last word before a pause | 1.4-1.8 | 1.95 | **2.1** |
| Speed change from three words to the next three | 23-26% | 33% | 35% |

Same detector for all, on the finished sound. Our sentences come from the script; Fern's from the captions, whose full stops are partly guessed from pauses, so his figures for "middle of a sentence" are if anything too low.

So his variation is not random. Many commas are run over, some become real breaths, and their lengths are uneven (0.1 to 1 s). Our own `run_on` step had cut the small pauses at commas and joins to the same short lengths. Word lengths already varied enough, so adding random wobble would make it worse. Still open: our voice lingers on the last word before a pause more than he does.

## Rules for our scripts

1. Open on something happening, 2-4 s, before the first word.
2. After the opening question or promise, one long moment (5-6 s): fast pictures, music up, title.
3. For every event ask: can the picture show it? Then write the line *up to* the event, stop, and go on after it. Never narrate what was just seen.
4. A moment needs something to happen in it: a hit, a light, a change. A slow camera on a still scene is only a gap.
5. For a hit: about 0.4 s of near silence, then the sound at full level, and down again just before the voice.
6. Elsewhere, join short sentences. 0.2-0.45 s between sentences, longer only before an important line.
7. Quotations get another voice.
8. Run through the background (`"pace"` 1.1-1.2) and slow down for the line that matters (0.75-0.85), or only for its last words (`"within"`).
9. Give the voice its commas back and let the kit decide which become breaths. A hesitation ("...") goes before the words that matter, not more than one or two a scene.

In the kit: `"hold": {"len", "kind", "dip"}` on a script line, `"after"`/`"wait"` on a shot, `"loud"`, `"light"`, `"flash"`, `"shake"`, `"roll"` for what happens in it. Every mix is compared with these ranges in `out/pacing.md` ([`pacing.py`](../_kit/pacing.py)).

## What it changed in our film (v4 to v5)

| | v4 | v5 | Fern |
|---|---|---|---|
| Words in one breath, middle / longest tenth | 6 / 11 | 10 / 19 | 8-14 / 17-26 |
| Pauses of 0.5-1 s, a minute | 10.1 | 2.6 | 1.6-5.7 |
| Moments without a voice in 3 minutes | 5 | 11-12 | 4-13 |
| Share of the film in them | 5% | about 20% (with the opening and the end) | 5-18% |
| Longest moment | 2.0 s | 5.8 s | 2.4-17.3 s |

v5 figures come from our own voice track, v4 and Fern from the speech detector. The same detector on v5's finished sound: 11 words in one breath, 11 moments in the film, longest 4.3 s (it takes some thunder for a voice).

## How far to trust it

- **Pauses** come from a speech detector (Silero) that works under music. On our v4, where the true voice track is known, it found 67 of the 78 pauses of 0.2 s or more, invented none, and measured them 0.06 s short (middle).
- **Words** come from YouTube's own captions, with a time per word. Their word *ends* are estimates; pauses don't depend on them.
- **Sound levels** are of the whole mix. Music and effects can't be told apart.
- Interview clips count as voice. Sponsor reads are included in the whole-video numbers.
- Rules 3, 4 and 7 are my reading of the stills and transcripts, not measurements. Nothing here measures what viewers prefer.

## What didn't work: setting the speed afterwards (v6, first v7)

Giving every line, and every word in it, its own speed by stretching the sound brought the averages into Fern's range, but a listener heard it: the speed changed too suddenly. The second v7 stretched nothing: the voice continued from its own last sentence, and `_kit/flow.py` compares neighbouring sentences: the middle change in speed from one to the next went from 23% to 12%, the largest tenth from 49% to 27% (four Fern samples of 100 s: 9 to 33% in the middle). These numbers only catch bad jumps: the version that sounded wrong was inside Fern's range too, so listen.

That v7 had another fault. Letting the voice continue from its own recording put a growing hum under it and chopped the first sound of most lines. The word check passed, because every word could still be understood. v8 reads two or three sentences in one go instead (`_kit/ming.py`), and `_kit/clean.py` checks every take for noise and chopped sounds.

## Tone and mix (v9)

15 excerpts of 90 s from the five videos against our film. Fern's voice can't be separated from his music, so the levels against the background are rough estimates.

| | Fern | v8 | v9 |
|---|---|---|---|
| Voice melody, 10 to 90%, semitones | about 6 (main narrator 4.3 to 6.1) | 11.1 | 7.1 |
| 100 to 200 Hz against the voice, dB | -5 | 0 | -3 |
| 3.2 to 5 kHz, dB | -14 | -8 | -13 |
| 5 to 8 kHz, dB | -11 | -8 | -12 |
| 8 to 12 kHz, dB | -13 | -16 | -16 |
| Voice over background, 200 to 1600 Hz, dB | 16 to 24 | 12 to 15 | 17 to 20 |
| Peaks over the average level, dB | 16 to 21 | 12 | 17 |
| Sides against the middle, dB | -9 to -25 | mono | -14 |

The boom and hardness of v8 came from our own voice filter, not from the recording. Still open: 4.4 syllables a second (Fern 4.6 to 5.4) and 6 words in one breath (Fern 8 to 14), which is up to the script.

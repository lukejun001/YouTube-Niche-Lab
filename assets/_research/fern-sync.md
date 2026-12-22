# How Fern times cuts and on-screen text against the narration

Measured on 2026-12-20 from the same five Fern videos as [fern-style.md](fern-style.md), using the lab analyzer's downloader with style research as the rights basis (approved by the user). Each video was downloaded, measured and deleted (`media_deleted: true` for all five). The script is [`fern_sync_study.py`](fern_sync_study.py), and the raw numbers are in [`fern-sync.json`](fern-sync.json). No transcripts or frames were kept. I reviewed six strips per video by eye, then deleted them.

## Method

- **Words:** the narration was timed word by word with the local Parakeet speech model, at about 0.08 s resolution (the kit's [`align.py`](../_kit/align.py)).
- **Cuts:** FFmpeg scene score above 0.3, the same as the analyzer.
- **Text:** Windows' built-in OCR read every frame at 5 frames per second ([`ocr_windows.ps1`](ocr_windows.ps1)). A word "appears" when it shows up after being absent for at least 1 s, and that time is compared with the nearest time the narrator says the same word (within 5 s).
- **Baseline:** every share below is compared with 4,000 random times in the same narration, so that a number means "more than chance".
- **Validation:** I ran the same text measurement on my own micro-history video, where the offsets are known. It found "PRISON" 3.15 s early against the true 3.24 s, and "STRAW" 1.83 s early against roughly 2.0 s. So it is accurate to about one OCR frame (0.2 s).

## Cuts

| | TlioXObelHU | 5pO-MTDW6nU | xV82vkJ5Pjw | kp0jkUqVuok | 03PJMQ5b2PE |
|---|---|---|---|---|---|
| Cuts during speech that fall in a pause (0.15 s+) | 29% (random 15%) | 45% (29%) | 41% (17%) | 44% (18%) | 47% (22%) |
| Cuts at a sentence start | 40% (random 23%) | 38% (25%) | 38% (22%) | 47% (21%) | 45% (27%) |
| Median time from cut to the next word | 0.14 s | 0.18 s | 0.14 s | 0.13 s | 0.18 s |
| Cuts per sentence: median / 90th percentile | 1 / 4 | 1 / 3 | 1 / 4 | 1 / 2 | 1 / 3 |

**What this means:**

- Fern cuts in the breath before a phrase, about 0.15 s before the first word.
- Cuts land about twice as often as chance at a sentence start or in a pause.
- They are not timed to the exact start of a word: cuts within 0.04 s of a word start are only slightly above chance in two videos, and at chance in the other three.
- The usual rhythm is one new shot per sentence, rising to 3–4 in fast list-like sentences.

## On-screen text

These rows cover title-like frames, meaning 12 words or fewer on screen. Frames with more text (documents, screenshots of web pages) are measured separately in the JSON.

| | TlioXObelHU | 5pO-MTDW6nU | xV82vkJ5Pjw | kp0jkUqVuok | 03PJMQ5b2PE |
|---|---|---|---|---|---|
| Text words that the narrator also says within 5 s | 15% | 50% | 30% | 27% | 21% |
| Text time minus voice time, median | **-0.32 s** | -1.14 s* | **-0.48 s** | **-0.59 s** | **-0.17 s** |
| Middle half of those offsets | -0.88 to -0.05 | -1.93 to -0.50 | -1.37 to -0.07 | -1.37 to +0.25 | -1.10 to +0.39 |
| Text more than 0.25 s *after* its word | 7% | 6% | 17% | 24% | 26% |
| How long a text word stays up, median | 2.0 s | 2.6 s | 2.0 s | 4.0 s | 2.6 s |

\* 5pO-MTDW6nU has a lot of interview footage with burned-in phrase subtitles, which show the whole phrase before it is spoken.

**What this means, checked against the strips:**

- **Text comes in before the word, not on it.** The usual lead is 0.2–0.6 s. Text after the word is the exception.
- **Labels arrive with their shot.** Name tags ("DOROTHY FASOLA"), map labels ("DUBAI", "SOCHI", "CRIMEA") and diagram labels ("Writer's room", "Production team") come in with the shot, in the beat before the narrator names them. Short counters ("800 members") pop right on the word.
- **Most on-screen text is not narrated.** Only 15–50% of text words are also spoken. The rest are labels, dates, sources, map names and UI that add context without being read out.
- **Interview clips carry small burned-in subtitles** of the interviewee's phrase, for the whole clip.
- **Text stays up for 2–4 s**, roughly the length of the phrase plus a beat.

## Defaults now in the kit

| Setting (`episode.json` `"sync"`) | Default | Why |
|---|---|---|
| `lead` | 0.3 s | A shot or label with an `"on"` word comes in this far before the word (Fern median 0.17–0.59 s) |
| `accent_lead` | 0.1 s | The [accent] word of a `bigtext` pops just ahead of the spoken word |
| `text_early` | 1.0 s | The check allows text up to 1 s before its word (Fern's middle half reaches about -0.9 to -1.4 s) |
| `text_late` | 0.25 s | …but only 0.25 s after it, since late text is the rare case in Fern |
| `tolerance` | 0.25 s | Captions: in and out within 0.25 s of their words |

## Writing guidance from this

- **Put shot changes at phrase starts.** Anchor `"on"` to the first word of the phrase that introduces the visual, not to a word in the middle.
- **Bring labels in with their shot**, a beat before they are named. Don't make a label wait for its word.
- **Don't narrate every label.** Dates, places and sources can sit on screen silently.
- **Write the screen and the voice in the same words** when they do overlap. Saying "did not" while the screen says "DIDN'T" reads as an error.

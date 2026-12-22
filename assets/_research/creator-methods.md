# How strong explainer channels make their videos, and what the kit can borrow

Researched 2026-12-19 from the creators' own pages, repos and interviews (no videos downloaded, no YouTube calls). I picked channels whose style matches the lab's concepts. "Confirmed" means the creator's own page or repo says it. Anything else is marked.

## The four channels

### Primer (Justin Helps): simulated blob creatures, evolution, game theory
Closest match to `evolution-games`, `ecosystem-rules`, `economic-islands`, `puzzle-economy`.

- **How (confirmed):** Videos were originally produced by a Python library that builds and animates objects in Blender ("high-level functions to build and animate objects in Blender"). Scripts run inside Blender through the Script Runner add-on. The root class wraps a Blender object and its keyframes, and the structure was borrowed from 3Blue1Brown's manim. Dependencies: Blender, TeX and dvisvgm for equations. The repo was archived in Dec 2023. ([dataeducation/primer](https://github.com/dataeducation/primer))
- **Now:** The newer toolset is [PrimerTools](https://github.com/Primer-Learning/PrimerTools), written in C# (653 commits, updated Oct 2026). Its folders include Animation, Camera, Graph, LaTeX, Simulation, StateChangeAnimationSystem and "Photoshoot". The blob models live in a private asset repo. The repo page doesn't say which engine it uses, and the owner says it isn't packaged for others.
- **Format signature:** A bespoke simulation per video, a recurring cute creature, and on-screen graphs that update as the sim runs ([interview](https://lironshapira.substack.com/p/justin-helps-primer-on-youtube-is)).
- **Lesson:** Build a reusable toolkit once (creatures, graphs, camera moves, a "state change" animation system) and each episode becomes mostly a new simulation rule.

### 3Blue1Brown (Grant Sanderson): animation made entirely in code
Match: `visual-riddles`, `everyday-algorithms`, `audio-world`, `language-lab`, `consumer-choices`.

- **How:** Every animation is Python code in his own manim library, which began as "a personal programming project" in college ([Dwarkesh interview](https://www.dwarkesh.com/p/grant-sanderson)). From the interview summary (not verbatim): he works alone with no editor, lays the animations out on a timeline, records the voiceover, and then edits for about a day. A secondhand write-up of his 2024 manim demo describes a live loop: an editor wired to a Python terminal, so he runs one line and sees the frame immediately ([Sola Fide](https://solafide.ca/blog/inside-3blue1brown-manim-animation-engine-part-1); lesson page: [3blue1brown.com](https://www.3blue1brown.com/lessons/manim-demo/)).
- **Community tooling:** [manim-voiceover](https://github.com/ManimCommunity/manim-voiceover) (MIT) makes animations wait for the narration. It can record your own voice during rendering, gives word-level timing via Whisper, and supports offline TTS through pyttsx3 (gTTS is free but online; Gemini and Azure are paid).
- **Lesson:** Fast preview of one scene, and voice-driven timing.

### Kurzgesagt: research-first illustrated motion design (a studio)
Match for look and rigor rather than tooling: `micro-history`, `animal-senses`, `map-counterfactual`, `data-mysteries`.

- **How:** Every video starts with a deep research dive ([kurzgesagt.org](https://kurzgesagt.org/what-we-do?visit=videos)). Outside experts review each video and a script goes through many drafts. Illustration comes next, then narration, then animation, with the voiceover setting the animators' timing. The tools are Illustrator, After Effects and Cinema 4D, and QA rounds follow the sketch, storyboard and first render. Their 2020 "1200 hours" video is the source for the effort figure, as reported by [GIGAZINE](https://gigazine.net/gsc_news/en/20200217-science-animation-making/). Their own research and fact-check post on Medium refused automated reading (403), so its details are not used here.
- **Lesson:** Keep a sources document and an expert or self-review gate before animating, and keep one consistent illustrated asset library. The 1,200 hours come from hand animation, which the kit replaces with code.

### Sebastian Lague: "Coding Adventures"
Match: `everyday-algorithms`, `data-mysteries`, `city-lab`.

- **How:** Each episode follows his own problem-solving journey rather than a tutorial ([YouTube fandom summary](https://youtube.fandom.com/wiki/Sebastian_Lague), [GameDev News](https://gamedev.net/news/3733-coding-adventure-improving-my-rubiks-cube-solver/)). He discusses his process in a Q&A video and links a video-tools repo he calls crude ([Games in Progress](https://www.gamesinprogress.com/indie-game-developers/sebastian-lague/answering-your-questions)). His GitHub account currently shows no public repos, so the tooling is unconfirmed.
- **Lesson:** The journey format: real attempts, failures and iterations, narrated. The assets are screen captures of a real build, not authored animation.

## New ways to generate assets, ranked by value for effort

| # | Method (borrowed from) | What it adds to the kit | Effort | Best concepts |
|---|---|---|---|---|
| 1 | **Single-scene live preview** (3Blue1Brown) | `render.py --scene why --at 0.5` renders one frame in about a second; a watch mode re-renders when `scenes.py` is saved | Small | all |
| 2 | **Voice-first, word-timed animation** (3Blue1Brown, Kurzgesagt) | Record your voice, run local Whisper (faster-whisper, free) for word timestamps, and scenes trigger on words: `cue("cycloid")` | Small–medium | all; best with a human voice |
| 3 | **Research + sources gate** (Kurzgesagt) | Per-episode `sources.md` plus a claim checklist the render refuses to skip (each narration claim gets a source or is marked as simulation) | Small | history, science, maps |
| 4 | **Manim backend** (3Blue1Brown) | Write scenes in manim CE (free) when the visual is equations, graphs or geometry; the kit keeps doing audio, captions, metadata and thumbnails | Medium | visual-riddles, everyday-algorithms, audio-world, language-lab |
| 5 | **Headless Blender backend** (Primer, original) | `blender -b -P scene.py` renders 3D cutaways and creatures to PNG frames for the kit to mux; free | Medium–large | machines-inside, infrastructure-race, material-microscope, animal-senses, design-evolution |
| 6 | **Simulation + recurring creature toolkit** (Primer, now) | A reusable 2D agent sim (NumPy) with an original creature sprite and live graphs; each episode changes one rule | Medium | evolution-games, ecosystem-rules, economic-islands, puzzle-economy, tiny-world-fiction |
| 7 | **Journey screen-capture format** (Sebastian Lague) | Record real builds (OBS, free), auto-trim silences with FFmpeg, and narrate over them; the kit adds titles, captions and metadata | Small to build, big to film | everyday-algorithms, data-mysteries, city-lab |

## Recommendation

1. **Do first:** add #1 and #2 to the kit. Together they take a few hours, every concept benefits, and they make a human voice nearly free to adopt, which is the biggest quality jump available.
2. **Then:** build #6, the simulation and creature toolkit. It unlocks five concepts at once and is the Primer model: tools once, cheap episodes after.
3. **For machines-inside**, the episode that was interrupted: it needs #5 (Blender). A 2D cross-section version is possible with the current kit, but a 3D cutaway is the format's selling point.

## Analyzing a specific YouTuber's style with numbers

This write-up covers how they make videos. To measure what their videos look like (cut rate, shot length, speech pace, loudness, sampled stills), the lab already has a download-analyze-delete tool:

```powershell
python -m niche_lab.analyze VIDEO_ID --rights-basis "<your basis>" --chat-frames
```

Run it on a few of a creator's videos in the main session (it downloads, so it was out of scope for this one). Its pacing numbers could become presets for the kit, for example target seconds per shot or narration words per minute.

# YouTube Niche Lab

Research-first, free-first niche discovery for original AI-assisted videos. This is not a viral-video copier. The engine proposes content where animation, simulation, research or storytelling can create a real quality advantage, gathers evidence, and distinguishes unknown competition from low competition.

## Quick start
Python 3.10+. The core tool has no dependencies; Linux, macOS and Windows are tested in CI.
```sh
python -m niche_lab research --subjects 8      # keyless evidence + output/report.html
python -m niche_lab subjects                   # names for --subject
python -m unittest discover -s tests -v
```
Optional extras: `python -m pip install anthropic` (Claude review), `python -m pip install "yt-dlp[default]"` plus FFmpeg (video sampling and frame extraction). On Windows: `winget install Gyan.FFmpeg`.

## Use it from a chatbot (no commands)
The lab ships a chatbot connector (Model Context Protocol), so a chat app can run all of it: setup checks, runs, describing videos, reviewing niches, reading the report and scheduling. Chat apps that start local MCP servers work: Claude Code (this repo's `.mcp.json` registers it; approve "niche-lab" when asked), Claude Desktop, Cursor, VS Code, LM Studio, Gemini CLI and others. Point them at `.venv\Scripts\python.exe` with the argument `niche_lab_mcp.py` (full paths). ChatGPT only connects to remote servers, so it can't use this one directly.

In a chat, say "work the niche lab". The chatbot checks `lab_status`, then loops `next_task` → do it → `submit_task` until the queue is empty. Tasks come most valuable first:
1. Describe competitor videos from their stills.
2. Confirm which newcomer breakouts are on topic.
3. Promote or decline discovered topics.
4. Advocate and sceptic reviews.
5. Write each idea's plan.

| Tool | What it does |
|---|---|
| `lab_status` | Setup, last run, evidence so far, open tasks, schedule, settings |
| `next_task` / `submit_task` | The work queue: everything a chat does to turn evidence into ideas |
| `start_pipeline` / `pipeline_progress` | One full run in the background |
| `niche_report` / `niche_detail` | Ideas ranked by stages passed; every check for one niche |
| `trends_links` / `import_trends` | Google Trends: links to download from, then the CSVs |
| `show_goal` / `set_goal` | Your success definition and stage targets |
| `record_prediction`, `add_pilot`, `import_pilot_analytics` | Stage 3: your own pilots |
| `schedule_pipeline`, `update_settings`, `list_concepts`, `discovery_candidates` | Running it |
| `open_keys_file` | Opens `.env` in Notepad, so keys never go through the chat |

**The end product is working ideas.** `output/ideas/README.md` ranks one dossier per niche. Each dossier holds:
- **Evidence:** stage checks, confirmed newcomer breakouts, the competitor study (pacing, speech, quality, weaknesses), interest outside YouTube, viewer requests, and review scores.
- **A plan written by the chat:** pitch, audience, angle, format, automation plan, 10+ episodes, pilot outline, title and thumbnail angles, risks, and kill criteria.

**What the best videos have in common.** Every run compares, per niche, the top quarter of videos by views per day since upload (videos at least a week old) with the rest. It looks at about 40 attributes: title wording (question, number, first person, "what if" and other hook words, ALL-CAPS), length band, captions, chapters, tags, description links, publish day and hour, topics, channel size, age and country. Where the lab analyzed the video, it adds pacing, speaking speed, loudness and the chat's quality notes. A chat task compares the top group's thumbnails with the rest. Results are patterns to test, not causes. Shorts (the API has no flag, so: 60 seconds or less, or up to 3 minutes tagged #shorts) are counted separately and left out of the main comparison, which covers long-form videos.

**Newcomer rhythm, repeat hits and live audiences.** From upload histories and comment pages the lab already fetches (no extra quota), each dossier shows how often the niche's newcomer channels upload, whether they hit the breakout view bar more than once (the niche carried them, not luck), and how many fetched comments are from the last 30 days.

**Other languages.** AI narration makes a second language cheap, so a niche crowded in English may be open elsewhere. A chat writes the search a native speaker would type for each niche (task `translate_queries`), then each run probes a few niche-language pairs (setting `market_languages`, default Spanish, Portuguese, German and French; `market_probes`, default 4 at 100 units each). Dossiers compare results, channels, newcomer breakouts and median views per day with the English searches. One search is a small sample, so treat it as a lead for a dubbed pilot, not a market size.

**YouTube search interest, no key needed.** Google Trends' API is invite-only, so the lab uses its download button instead. A chat gives you ready-made links (`trends_links`: YouTube Search, five years, five niches each), you download "Interest over time" on each page, and the chat imports the CSVs from your Downloads folder (`import_trends`). Each niche then shows rising, falling or flat: the last 13 weeks against the same weeks a year earlier, with changes under 20% called flat. Trends numbers are relative within one download, so they show direction, never search counts, and they don't pass a gate on their own.

YouTube's developer-policies guide accepts simple calculations such as average daily views for any API client, but lists ratios (views per subscriber, likes per 1,000 views, a video against its channel's usual) as allowances for audited developers. Those stay off until you apply through YouTube's API quota and compliance form (use case "Analytics & Reporting") and turn on `youtube_audited_metrics`.

**Reddit.** The `reddit` stage adds, per niche: last month's top posts, the communities they came from, the questions people ask, requests for videos or explanations, and YouTube videos people share. Reddit has no self-serve API access: request it with Reddit's form and describe this use honestly. Reddit's pages say research outside its university program isn't allowed, and use for a monetised business counts as commercial, needing a separate agreement. Only counts, titles and links are stored, and they're deleted after 48 hours.

[research/metrics.md](research/metrics.md) lists every metric the lab has, collects but doesn't use yet, and can't get.

Without a chat, `python -m niche_lab pipeline` does one run; progress is in `state/pipeline/`.

## From idea to "high likelihood": three gates
No desk research can promise a niche will work, so the lab judges every niche, curated or discovered, against targets you set in advance (`state/goal.json`, via `set_goal`), and only a niche through all three gates earns "high likelihood".

| Stage | Passes when | Evidence comes from |
|---|---|---|
| 1. Desk evidence | At least 3 snapshots over 7+ days; 2+ newcomer channels (under 10,000 subscribers or under a year old) with a video past 20,000 views in 90 days; advocate **and** sceptic reviews; demand, entry, AI advantage, automation fit and policy safety at 3+ (the lower of the two reviews counts) | Daily scouting, comments, channel histories, chat reviews |
| 2. Competitor study | 4+ competitor videos analyzed with notes (1+ from a small channel), then a review saved after them confirming quality gap and episode headroom at 3+ | The analyzer and chat frame notes |
| 3. Your pilots | 5+ of your pilots published 28+ days ago, each forecast before publishing, with median CTR, average % viewed and views beating your targets | Your YouTube Studio export |

The default targets are starting guesses: replace them after your first pilots. Results are in `output/gates.md` and `gates.json`, and each run appends them to `state/findings/gates-history.jsonl`, so you can watch a niche rise or fade.

**Information compounds.** Every run archives its scouting as a dated snapshot, so the lab sees more videos and channels each week (newest uploads are searched for a third of the niches each day) and each video's views at several dates. It also collects comments and newcomer channels' upload histories, and runs discovery:
- **Comment requests:** viewers asking for videos that don't exist yet.
- **Wikipedia reader neighbours:** which articles readers of each subject open next, from the monthly clickstream (about 450 MB, streamed once a month; only the rows about the lab's subjects are kept).
- **Probes:** a few budgeted YouTube searches per run on the most promising new topics, recording newcomer breakouts there.

A chatbot can promote a good candidate to a concept, and every later run scouts it like the curated ones. YouTube API data is deleted or stripped after 30 days, as YouTube's terms require. The lab's own conclusions (reviews, gate results, measurements, notes) are kept. Newcomer breakouts are raw public records that pass plain thresholds; the lab computes no channel scores, because the YouTube API's terms require approval for those.

Two more rubric dimensions support this: **automation fit** (how much of a better video an automated pipeline can make, and the hours left) and **policy safety** (risk under YouTube's inauthentic-content and AI rules).

### Keys
Run `python -m niche_lab doctor --init` to create `.env` (git-ignored) from `.env.example` and see which features are ready; add `--live` to test the YouTube key with one 1-unit request. Fill in what you use. Variables already set in your shell or CI always win over `.env`. Never commit keys.

## Commands
| Command | What it does | Needs |
|---|---|---|
| `doctor` | Which features are ready here; `--init` creates `.env`, `--live` tests the YouTube key | nothing |
| `research` | Wikipedia (and `--hn` Hacker News) subject interest, hypotheses, report, review packet. `--concepts` / `--concept ID` add the curated concepts; `--collected ephemeral` attaches collected evidence | nothing |
| `generate` | Writes all 240 subject x format hypotheses to JSON | nothing |
| `concepts` | Lists 24 curated channel premises | nothing |
| `youtube "query"` | Raw recent search results and channel metadata | YouTube key |
| `youtube-batch` | Bounded discovery benchmark across subjects | YouTube key |
| `scout` | Bounded pass over the curated concepts, with small-channel sampling and Stack Exchange and Crossref leads | YouTube key |
| `watch --serve` | Watch sheet: scouted videos in YouTube's own player with a notes form; saves `watch-notes.csv` | scout output |
| `review` | Optional, paid: Claude drafts rubric reviews with cited web evidence | Anthropic SDK + credentials |
| `python -m niche_lab.collect ...` | Upload histories, comments, transcript queue, local frames | see [the collection guide](research/expanded-data.md) |
| `calibrate` | Compares review scores with your own pilots' YouTube Studio analytics | a Studio export |

## Finding niches, end to end
```sh
python -m niche_lab doctor --init --live                    # 1. setup check
python -m niche_lab scout --limit 12 --budget 28             # 2. YouTube sample, concepts 1-12
python -m niche_lab scout --limit 12 --budget 28 --offset 12 #    concepts 13-24 (scout-12.json)
python -m niche_lab watch --serve                            # 3. watch the shortlist, take notes, "Save to lab"
python -m niche_lab.analyze --from-scout ephemeral --per-concept 2 --transcribe --rights-basis "..."  # and/or: download, measure, delete
python -m niche_lab.collect history CHANNEL_ID ...           # 4. optional: channel histories, comments, transcripts
python -m niche_lab.collect comments VIDEO_ID
python -m niche_lab research --subjects 0 --concepts --collected ephemeral   # 5. hypotheses + evidence
python -m niche_lab review --id concept-city-lab --id concept-evolution-games # 6. paid Claude drafts; verify them
python -m niche_lab research --subjects 0 --concepts --collected ephemeral --reviews output/claude-reviews.csv
python -m niche_lab calibrate --analytics "Table data.csv" --pilots pilots.csv --reviews output/claude-reviews.csv  # 7. after pilots
```
Everything you collect goes into `ephemeral/`. The scout report links videos and channels to concepts, so histories, comments, transcripts (`--authorized-export ephemeral/transcripts`) and watch notes all reach the right hypothesis. `research --collected` puts them in the review packet. The Claude reviewer uses them first, and may cite their URLs.

### Audio and video
The YouTube Data API only gives metadata: titles, numbers, thumbnails. YouTube's terms don't allow downloading, so the analyzer only does it temporarily, on the rights basis you record. There are three ways to learn what videos actually look and sound like:
- **Watch sheet** (`watch --serve`): plays each shortlisted video in YouTube's own embedded player, small channels first, with a notes form for hook, visuals, audio, pacing, effort, quality and weak spots. Notes are saved to `ephemeral/watch-notes.csv` and count as first-hand evidence in reviews. Players don't load from `file://`, so use `--serve`. It binds to 127.0.0.1 only and picks a free port if 8765 is taken.
- **Analyze** (`python -m niche_lab.analyze`): downloads each video into a temporary folder, measures it locally, then deletes the folder (media and frames) before the next video, also on errors. Only a small JSON summary is kept in `ephemeral/analysis/`. Measurements: length, resolution, scene cuts per minute, median shot length, time to first cut, silence share, loudness. `--transcribe` adds a transcript summary (language, words per spoken minute, the opening 2,500 characters) from the first free route that works: caption exports already saved, YouTube's own captions (subtitles only, seconds), NVIDIA Parakeet on this PC (`pip install "onnx-asr[cpu,hub]"`, about 10 minutes of audio in under a minute), Groq or Cloudflare Workers AI free tiers (keys in `.env`, a few audio hours a day, counted in `state/stt-usage.json`), then faster-whisper. Set `STT_ORDER` in `.env` to change the order. `--chat-frames` (free) keeps 12 small stills in `ephemeral/analysis/pending-frames/` after the video is deleted; a chatbot describes them through the connector (or `--pending` / `VIDEO_ID --save-notes notes.json`), which deletes the stills. `--describe` (paid) has Claude describe 12 sampled frames: footage type, hook, visuals, effort, quality and weak spots, about a cent per video. Your `--rights-basis` is recorded in every result. Fair use is a copyright doctrine, while YouTube's terms are a separate obligation: the risk is YouTube temporarily blocking your IP. So the analyzer processes one video at a time with `--pause 20` seconds between downloads, never uses cookies or a login, never retries, and stops the run at the first rate limit or bot check.
  ```sh
  python -m niche_lab.analyze --from-scout ephemeral --per-concept 2 --transcribe --rights-basis "fair use: temporary research copy, deleted after analysis"
  ```
  Re-running skips finished videos. `research --collected ephemeral` attaches the results, and reviews weigh human watch notes above AI frame notes.
- **Transcripts**: the existing rate-aware queue, for what the narration says.
- **Frames**: only from media you have the rights to (`collect frames`, `video_sample`).

## Calibration
After you publish pilots, export YouTube Studio > Analytics > Advanced mode as CSV and use `Table data.csv`. Write a `pilots.csv` with `video_id,hypothesis_id` for each pilot, then run `calibrate`. It reports rank correlations between review scores and your own views, average view duration, CTR and so on. With a few pilots these are anecdotes: weights are never changed automatically.

## Reports
`research` writes to `output/`: `report.html` (sortable, filterable, works offline), `report.json`, `review-template.csv`, and `review-packet.json` (structured evidence-review instructions). The subject table is sorted by observed Wikipedia readership, not by predicted YouTube success. Wikipedia and HN interest do not measure YouTube demand. Scores are provisional judgments, not calibrated predictions: no opportunity score is given until every review dimension has evidence, and partly reviewed hypotheses are labeled as such.

## Reviewing hypotheses
Fill `output/review-template.csv` by hand, or draft reviews with Claude, then rerun with the reviews:
```sh
python -m niche_lab research --subject Bridges --subject "Game theory"
python -m niche_lab review --limit 3                 # or: --id bridges-simulation
python -m niche_lab research --subject Bridges --subject "Game theory" --reviews output/claude-reviews.csv
```
The reviewer uses Claude Opus 5.5 with web search. It is off by default, never runs in CI, and costs money per hypothesis: each run is bounded by `--limit` (default 3) and `--searches` (default 8 per hypothesis), and prints token, search and approximate cost totals. Server-side refusal fallback is enabled. Guards against made-up evidence:
- every cited URL is checked against what web search actually returned; unverified links are kept in `claude-reviews.json` but flagged;
- `quality_gap`, `entry_ease` and `audience_demand` lose their score when none of their sources was seen;
- unsupported dimensions stay blank (unknown, not zero), and every row is labeled as an AI draft to verify.

Credentials: `ant auth login`, or set `ANTHROPIC_API_KEY`.

## YouTube data
Create an official YouTube Data API key and set `YOUTUBE_API_KEY` locally or as a repository Actions secret. For Actions, the workflow prefers `YOUTUBE_KEY`, then `YOUTUBE_API_KEY`, then `GENERAL_DEVELOPMENT_KEY`.

The `youtube` command displays raw recent search results and metadata, channel subscriber counts where public, and records the search page budget. It does not persist responses or calculate derived YouTube statistics. Check YouTube API policy and obtain any necessary analytics/storage approvals before implementing derived metrics. Search results are not a census. Google Trends links provide manual demand investigation; automated Trends API requires access. No unofficial scraping or paid APIs are enabled.

## Curated opportunity scout
`python -m niche_lab scout --limit 12 --budget 28 --days 90 --extra 6` runs a bounded discovery pass; use `--offset 12` for the second half. Plain YouTube searches return mostly Shorts, so every niche also gets a long-video search on each run (4-20 minutes one day, over 20 the next), sorted by views. Videos found only that way are hits by design and are left out of median views. Each query retains at most 12 individual public video records plus their raw channel metadata for human review. The private Actions artifact expires after one day; delete local copies within 30 days, refresh before use, do not commit data, and do not reuse third-party audiovisual content. No automated ranking, market size or ratios are derived from YouTube API data. Independent Stack Exchange questions and Crossref bibliography are research leads, not platform demand. Check content licenses. See [initial opportunities](research/initial-opportunities.md) and [free assets](research/free-assets.md). Official API policies: https://developers.google.com/youtube/terms/developer-policies and https://developers.google.com/youtube/terms/derived-metrics-policy. Apply for analytics permission before adding derived metrics.

## Cloud tests
Actions runs unit tests on Ubuntu and Windows (Python 3.10 and 3.12), then a cross-domain live keyless smoke test. Manual dispatch can select a larger sample. Reports are artifacts, not public web deployments. On pushes, the live YouTube benchmark uses at most eight search pages when a supported YouTube secret is configured, and the default push run uses 32 search pages in total; shared daily project quota still applies. Pull requests do not receive the key. Diagnostics show query success, pagination and raw response record counts (not market metrics). Network failures are never converted to zero demand. No paid API or automated LLM calls run in CI.

## Expanded data collection and video sampling
See [the collection guide](research/expanded-data.md) for paginated upload histories, public comments, a resumable rate-aware transcript queue, and free local frame extraction (`python -m niche_lab.collect --help`). See [video sampling](research/video-sampling.md) for low-resolution, temporary acquisition and timestamped frame extraction on media you are authorized to download and process.

## Next milestones
- Free sources checked on 2026-12-19, not wired in yet: Wikipedia clickstream dumps (what readers look for next), GitHub search (activity in tech niches), Supadata (100 caption fetches a month), and Cloudflare or Groq free vision models to describe stills in scheduled runs with no chat. Google Trends' API is still invite-only alpha; Reddit's API needs approval; Mistral, Hugging Face and GitHub Models no longer offer free API use.
- Validate each source for freshness, coverage, deduplication, price and rights before adding paid sources.
- Blind pilot comparisons of Claude-drafted versus human reviews.
- Pilot original videos and calibrate with `calibrate`. Do not infer competitor retention, revenue or CTR from public metadata.

No subscriptions or external deployments are required. No real market ranking is claimed until live data and creative reviews are available.

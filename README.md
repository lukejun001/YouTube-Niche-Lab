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

### Keys
Copy `.env.example` to `.env` (git-ignored) and fill in what you use. Variables already set in your shell or CI always win over `.env`. Never commit keys.

## Commands
| Command | What it does | Needs |
|---|---|---|
| `research` | Wikipedia (and `--hn` Hacker News) subject interest, hypotheses, report, review packet | nothing |
| `generate` | Writes all 240 subject x format hypotheses to JSON | nothing |
| `concepts` | Lists 24 curated channel premises | nothing |
| `youtube "query"` | Raw recent search results and channel metadata | YouTube key |
| `youtube-batch` | Bounded discovery benchmark across subjects | YouTube key |
| `scout` | Bounded pass over the curated concepts, with Stack Exchange and Crossref leads | YouTube key |
| `review` | Optional, paid: Claude drafts rubric reviews with cited web evidence | Anthropic SDK + credentials |
| `python -m niche_lab.collect ...` | Upload histories, comments, transcript queue, local frames | see [the collection guide](research/expanded-data.md) |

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
`python -m niche_lab scout --limit 12 --budget 24 --days 90 --extra 6` runs a bounded discovery pass; use `--offset 12` for the second half. Each query retains at most 12 individual public video records plus their raw channel metadata for human review. The private Actions artifact expires after one day; delete local copies within 30 days, refresh before use, do not commit data, and do not reuse third-party audiovisual content. No automated ranking, market size or ratios are derived from YouTube API data. Independent Stack Exchange questions and Crossref bibliography are research leads, not platform demand. Check content licenses. See [initial opportunities](research/initial-opportunities.md) and [free assets](research/free-assets.md). Official API policies: https://developers.google.com/youtube/terms/developer-policies and https://developers.google.com/youtube/terms/derived-metrics-policy. Apply for analytics permission before adding derived metrics.

## Cloud tests
Actions runs unit tests on Ubuntu and Windows (Python 3.10 and 3.12), then a cross-domain live keyless smoke test. Manual dispatch can select a larger sample. Reports are artifacts, not public web deployments. On pushes, the live YouTube benchmark uses at most eight search pages when a supported YouTube secret is configured, and the default push run uses 32 search pages in total; shared daily project quota still applies. Pull requests do not receive the key. Diagnostics show query success, pagination and raw response record counts (not market metrics). Network failures are never converted to zero demand. No paid API or automated LLM calls run in CI.

## Expanded data collection and video sampling
See [the collection guide](research/expanded-data.md) for paginated upload histories, public comments, a resumable rate-aware transcript queue, and free local frame extraction (`python -m niche_lab.collect --help`). See [video sampling](research/video-sampling.md) for low-resolution, temporary acquisition and timestamped frame extraction on media you are authorized to download and process.

## Next milestones
- Compare multiple query variants and sample new/small channels including unsuccessful videos.
- Validate each source for freshness, coverage, deduplication, price and rights before adding paid sources.
- Blind pilot comparisons of Claude-drafted versus human reviews.
- Pilot original videos; use owned YouTube Analytics to calibrate rankings. Do not infer competitor retention, revenue or CTR from public metadata.

No subscriptions or external deployments are required. No real market ranking is claimed until live data and creative reviews are available.

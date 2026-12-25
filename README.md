# YouTube Niche Lab

**Privacy Policy:** [PRIVACY.md](PRIVACY.md) ? **Terms of Service:** [TERMS.md](TERMS.md)

Research-first, free-first niche discovery for original AI-assisted videos. This is not a viral-video copier. The engine proposes content where animation, simulation, research or storytelling can create a real quality advantage, gathers evidence, and distinguishes unknown competition from low competition.

## Run
Python 3.10+; no dependencies.
```sh
python -m niche_lab generate
python -m niche_lab research --subjects 8
python -m unittest discover -s tests -v
```
Reports: output/report.json, output/report.html, output/review-template.csv, output/review-packet.json (structured evidence review instructions for Claude). The report has a separate subject-interest table, sorted by observed Wikipedia readership, not by predicted YouTube success. Select topics with repeated --subject flags. Review the supplied CSV using original evidence and rerun with --reviews PATH. Scores are provisional judgments, not calibrated predictions. Wikipedia and HN interest do not measure YouTube demand; no final opportunity score without evidence for all review dimensions.

## YouTube data
Create an official YouTube Data API key and set YOUTUBE_API_KEY locally or as a repository Actions secret. For repository Actions secrets, the workflow prefers YOUTUBE_KEY, then YOUTUBE_API_KEY, then GENERAL_DEVELOPMENT_KEY. Never commit keys. Run:
```sh
python -m niche_lab youtube "bridge engineering simulation" --pages 2
```
The command displays raw recent search results and metadata, channel subscriber counts where public, and records search page budget. It does not persist responses or calculate derived YouTube statistics. Check YouTube API policy and obtain any necessary analytics/storage approvals before implementing derived metrics. Search results are not a census. Google Trends links provide manual demand investigation; automated Trends API requires access. No unofficial scraping or paid APIs are enabled.

## Cloud tests
Pushes, pull requests and default manual runs use **zero YouTube search pages**. Unit tests use fixtures for YouTube discovery and scouting. The keyless research step still checks external sources. The separate expanded-data workflow can fetch histories and comments without using YouTube search.

To check live search, manually run **Niche Lab tests and live evidence** and select one option for `youtube`. The default is `disabled`. Choose `discovery` for two Bridges queries or `scout` for two queries about the first concept. Each mode needs a configured key and allows at most two search pages. Metadata lookups and transport retries can add requests. The previous boolean input has been replaced by these choices.

## Next milestones
- Compare multiple query variants and sample new/small channels including unsuccessful videos.
- Validate each source for freshness, coverage, deduplication, price and rights before adding paid sources.
- Add an optional Claude-based hypothesis/review adapter with structured output and cited evidence, and blind pilot comparisons.
- Pilot original videos; use owned YouTube Analytics to calibrate rankings. Do not infer competitor retention, revenue or CTR from public metadata.

No subscriptions or external deployments are required. No real market ranking is claimed until live data and creative reviews are available.

Run the discovery benchmark locally with `python -m niche_lab youtube-batch --subject Bridges --subject 'Game theory' --budget 4`. To inspect actual raw video records interactively, use the `youtube` command. No competitor analytics are inferred by the batch.

## Curated opportunity scout
`python -m niche_lab concepts` lists 24 specific channel premises (not just subject/format permutations). Run `python -m niche_lab scout --limit 12 --budget 24 --days 90 --extra 6` for a bounded discovery pass; use --offset 12 for the second half. Each query retains at most 12 individual public video records plus their raw channel metadata for human review. The private Actions artifact expires after one day; delete local copies within 30 days, refresh before use, do not commit data, and do not reuse third-party audiovisual content. No automated ranking, market size or ratios are derived from YouTube API data. Independent Stack Exchange questions and Crossref bibliography are research leads, not platform demand. Check content licenses. See research/initial-opportunities.md and research/free-assets.md. Official API policies: https://developers.google.com/youtube/terms/developer-policies and https://developers.google.com/youtube/terms/derived-metrics-policy. Apply for analytics permission before adding derived metrics. This local command can use up to 24 search pages from the shared project quota. No paid API or automated LLM calls.

## Expanded data collection
See [the collection guide](research/expanded-data.md) for paginated upload histories, public comments, a resumable rate-aware transcript queue, and free local frame extraction. Run `python -m niche_lab.collect --help`.

## Optional video sampling
See [video sampling](research/video-sampling.md) for low-resolution, temporary acquisition and timestamped frame extraction on media you are authorized to download and process. The optional adapter is separate from the official API collector.

## Sample film

[The Ice King v10](films/ice_king/README.md) includes a GPU renderer, updated titles, chapter markers and English subtitles. The film uses the project's v9 release assets and requires no live YouTube searches.

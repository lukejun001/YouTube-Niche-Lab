# Metrics inventory

What the lab measures to find niches, what it collects but doesn't use yet, and what it can't get. Checked against the code on 2026-12-22.

## What the lab has and uses

| Metric | Source | Cost | How it's used |
|---|---|---|---|
| Video title, channel, publish date | YouTube Data API (scout, every run) | Part of about 7,000 units a day for 29 niches: one plain and one long-video search each, plus newest uploads for a third of them | Sampling, newcomer breakouts, dossiers |
| Video view count | YouTube Data API | Same | Breakout threshold (20,000 views by default) |
| Video view count over time, and views gained between snapshots | Dated snapshots, 30-day window | Free | Shown in breakouts and dossiers (simple arithmetic on API data) |
| Video length | YouTube Data API | Same | Watch sheet, competitor study |
| Channel subscribers (when public) | YouTube Data API | Same | Small-channel sampling, newcomer test (under 10,000) |
| Channel creation date | YouTube Data API | Same | Newcomer test (channel under a year old when the video came out) |
| Newcomer breakouts per niche | Plain thresholds on the fields above, confirmed on topic by a chat | Free | Stage 1 gate (2+ channels) |
| Videos and channels seen; snapshot count and span | Snapshots | Free | Stage 1 gate (3+ snapshots over 7+ days) |
| Comments: text, likes, reply counts, dates | YouTube Data API (newcomer and small-channel videos) | 1 unit per page | Viewer requests, reviewers' audience evidence |
| Viewer requests ("can you make one about...") | Comment text, pattern match | Free | Discovery, dossiers |
| Channel upload histories (recent uploads with their stats) | YouTube Data API | About 2 units per channel | Reviewers' evidence on newcomer channels |
| Pacing: scene cuts per minute, median shot length, time to first cut | FFmpeg on a temporary download | Free | Competitor study, dossiers |
| Audio: silence share, silent gaps, loudness (LUFS), loudness range | FFmpeg | Free | Competitor study |
| Length, resolution, frame rate | ffprobe | Free | Competitor study |
| Transcript: words, speaking pace, language, opening 2,500 characters | YouTube captions, Parakeet, Groq, Cloudflare or Whisper | Free | Competitor study, reviews |
| Frame notes: hook, visuals, audio, structure, weakness, footage types, effort, quality 0-5 | A chat looking at 12 stills | Free with a chat app | Stage 2 gate, dossiers' "angle" |
| Human watch notes (same fields) | Watch sheet | Your time | Reviews (weighted above AI notes) |
| Wikipedia readership per concept: daily readers, change vs the previous 28 days | Wikimedia pageviews (signals stage) | Free | Dossiers, reviews (interest, not YouTube demand) |
| Hacker News stories, last 28 days vs the 28 before | Algolia HN API (signals stage) | Free | Dossiers (tech-leaning interest) |
| Stack Exchange questions on the topic | Stack Exchange API (scout, all concepts) | Free, 300 a day without a key | Reviewers' evidence of unanswered curiosity |
| Recent research papers | Crossref (scout, all concepts) | Free | Episode material, credibility |
| Wikipedia reader neighbours (articles read next) | Monthly clickstream (about 450 MB, streamed) | Free | Discovery of adjacent niches |
| Probe results for new topics | YouTube search, 4 per run | 100 units each | Discovery: promote or decline |
| 8 rubric scores (AI advantage, quality gap, entry ease, creative headroom, production economics, audience demand, automation fit, policy safety) | Advocate and sceptic chat reviews; the lower score counts | Free with a chat app | Stage 1 and 2 gates, ranking |
| Views per day since upload; views gained per day between snapshots | Simple calculations from YouTube API data (accepted by YouTube's guide for any client) | Free | Top-vs-rest comparison per niche (videos 7+ days old) |
| Title wording: length, words, number, starts with number, question, first person, "you", ALL-CAPS words, brackets, emoji, hook words | Video title (scout features) | Free | Top-vs-rest patterns |
| Length band, captions uploaded, HD, chapters, tags, description length, links and hashtags, category, language, topics, publish day and hour (UTC) | Same `videos` call, now with topic details (no extra quota) | Free | Top-vs-rest patterns |
| Channel country, video count and total views | Same `channels` call | Free | Top-vs-rest patterns |
| Shorts vs long-form (guessed: 60 seconds or less, or up to 3 minutes tagged #shorts; the API has no flag) | Video length and title/description | Free | Count and median views per day per format; top-vs-rest runs on long-form only, Shorts separately |
| Newcomer upload rhythm: uploads in the last 90 days, median days between uploads, Shorts vs long-form | Channel upload histories | Free (already collected) | Dossiers ("How the newcomer channels post"), reviews |
| Repeat hits: how many of a newcomer's uploads (14+ days old) passed the breakout view bar | Channel upload histories | Free | One hit or repeat hits: did the niche carry them, or luck? |
| Comment recency: fetched comments posted in the last 30 days, age of the newest | Comment pages | Free | Dossiers ("Is the audience still active?"), reviews |
| Other-language markets: results, channels, videos in that language, newcomer breakouts, median views per day | YouTube search with relevanceLanguage, a search written by a chat (task translate_queries) | 100 units per probe, 4 per run by default | Dossiers ("Other languages"), reviews; compared roughly with the English searches |
| YouTube search interest per niche: rising, falling or flat against the same weeks a year earlier | Google Trends CSVs the user downloads (`trends_links`, `import_trends`) | Free, a few clicks | Dossiers, reviews; relative interest, not search counts |
| Thumbnails of the fastest videos vs the rest | Public thumbnail images, fetched for one look and not stored | Free | Chat task study_thumbnails |
| Reddit: posts last month, median score and comments, communities and their size, questions, requests, YouTube videos shared | Reddit Data API (needs approved access) | Free tier | Dossiers, reviews |
| Your pilots: views, watch hours, average view duration, average % viewed, CTR, impressions, subscribers gained | YouTube Studio export | Free | Stage 3 gate, `calibrate` |
| Forecasts made before publishing | `record_prediction` | Free | Stage 3 gate; checks how far to trust reviews |

## Collected but not used yet (cheap to add)

| Metric | Where it already is | What it would add |
|---|---|---|
| Views per subscriber, likes and comments per 1,000 views, times the channel's median views | Built, off by default (`youtube_audited_metrics`) | YouTube lists these ratios as allowances for audited developers: apply first |
| Channel total views and video count | Scout snapshots | Average views per video (a ratio: needs the audit). Repeat hits already answer "lucky once or steady" |
| Topic categories (Wikipedia topic links) on history videos | Channel histories (`topicDetails`) | Cross-check niche labels |
| Search "more results available" flag | Scout | A rough sign of how crowded a query is (YouTube's total-results figure is not kept) |

## What the lab doesn't have

| Metric | Why not | Possible route |
|---|---|---|
| YouTube search volume per keyword (actual counts) | No public API. Trends downloads give direction only; the Google Trends API is still an invite-only alpha | Apply for the Trends alpha; YouTube autocomplete is undocumented and a terms grey area |
| Competitors' impressions, CTR, retention, watch time, traffic sources | Private to each channel | None. Only your own pilots have these (Studio) |
| RPM, CPM and revenue by niche | Private; third-party estimates are guesses | Your own pilots after monetisation |
| Audience age, gender and country | Private | Your own pilots (Studio) |
| Subscriber growth history of other channels | The API gives the current, rounded count only | Snapshots track it for 30 days; longer needs paid services (Social Blade) |
| Long-term view history (over 30 days) | YouTube's terms: API data refreshed or deleted within 30 days | Keep the lab's own conclusions (done); audited developers can apply for longer storage |
| Scores or rankings computed from API data | YouTube's derived-metrics policy needs approval | Raw records plus thresholds (current approach), or apply as an audited developer |
| Audience retention curves | Not in Studio's table export | Your own channel via the YouTube Analytics API (OAuth); not built |
| Reddit discussion volume | Built; needs approved Reddit API access | Apply with Reddit's form; Reddit treats monetised use as commercial |
| Full non-English coverage | Only rotating probes (one search per niche and language, refreshed about monthly) | Raise market_probes, or promote a strong language-niche pair to its own concept |
| Sponsorship and affiliate potential | No data source | Manual research |
| Reach of AI-made videos specifically (do viewers accept them?) | No label on YouTube videos | Your pilots; frame notes can flag AI-looking footage |

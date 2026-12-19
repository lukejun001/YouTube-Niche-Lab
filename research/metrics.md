# Metrics inventory

What the lab measures to find niches, what it collects but doesn't use yet, and what it can't get. Checked against the code on 2026-12-19.

## What the lab has and uses

| Metric | Source | Cost | How it's used |
|---|---|---|---|
| Video title, channel, publish date | YouTube Data API (scout, every run) | Part of about 5,500 units a day | Sampling, newcomer breakouts, dossiers |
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
| Your pilots: views, watch hours, average view duration, average % viewed, CTR, impressions, subscribers gained | YouTube Studio export | Free | Stage 3 gate, `calibrate` |
| Forecasts made before publishing | `record_prediction` | Free | Stage 3 gate; checks how far to trust reviews |

## Collected but not used yet (cheap to add)

| Metric | Where it already is | What it would add |
|---|---|---|
| Like and comment counts per video | Scout snapshots | Engagement signals. A ratio would be a derived metric, so it would have to be shown side by side, not as a score |
| Channel total views and video count | Scout snapshots | How prolific a newcomer is (one lucky hit or a steady channel) |
| Topic categories (Wikipedia topic links) on history videos | Channel histories (`topicDetails`) | Cross-check niche labels |
| Upload frequency of newcomer channels | Channel histories | Posting cadence that works in the niche |
| Comment dates | Comments | Whether a video's audience is still active |
| Search "more results available" flag | Scout | A rough sign of how crowded a query is (YouTube's total-results figure is not kept) |

## What the lab doesn't have

| Metric | Why not | Possible route |
|---|---|---|
| YouTube search volume per keyword | No public API. The Google Trends API is still an invite-only alpha | Apply for the Trends alpha; YouTube autocomplete is undocumented and a terms grey area |
| Competitors' impressions, CTR, retention, watch time, traffic sources | Private to each channel | None. Only your own pilots have these (Studio) |
| RPM, CPM and revenue by niche | Private; third-party estimates are guesses | Your own pilots after monetisation |
| Audience age, gender and country | Private | Your own pilots (Studio) |
| Subscriber growth history of other channels | The API gives the current, rounded count only | Snapshots track it for 30 days; longer needs paid services (Social Blade) |
| Long-term view history (over 30 days) | YouTube's terms: API data refreshed or deleted within 30 days | Keep the lab's own conclusions (done); audited developers can apply for longer storage |
| Scores or rankings computed from API data | YouTube's derived-metrics policy needs approval | Raw records plus thresholds (current approach), or apply as an audited developer |
| Thumbnail and title analysis | Thumbnails aren't fetched; descriptions and tags are dropped | Fetch thumbnail URLs and have a chat compare them (cheap) |
| Audience retention curves | Not in Studio's table export | Your own channel via the YouTube Analytics API (OAuth); not built |
| Reddit discussion volume | Reddit's API now needs approval | Apply; or use Stack Exchange and HN (done) |
| Shorts vs long-form split | Not separated | Video length is known; easy to split |
| Non-English markets | All searches are English | Add per-language concepts and queries |
| Sponsorship and affiliate potential | No data source | Manual research |
| Reach of AI-made videos specifically (do viewers accept them?) | No label on YouTube videos | Your pilots; frame notes can flag AI-looking footage |

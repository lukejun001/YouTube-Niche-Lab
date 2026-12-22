"""What the best videos in a niche have in common.

For each niche, every video the lab has seen (all snapshots in the 30-day window) gets views per day since upload
and views gained between snapshots (simple calculations YouTube's guide accepts for any API client), always next
to the raw numbers. With audited=True (only after YouTube approves an audit) ratios are added: views per subscriber,
likes and comments per 1,000 views, times the channel's median views. Videos are sorted by
views per day; the top quarter is compared with the rest on title wording, length, captions, chapters, publish
time, topics, channel size and age, and, where the lab analyzed the video, pacing, speech rate, loudness and the
chat's quality notes. Shorts (the API has no flag: 60 seconds or less, or up to 3 minutes tagged #shorts) are
counted separately and left out of the main comparison, which covers long-form videos. The differences are patterns to test, not causes: samples are small and search-biased.

Per-video records go to ephemeral/performance.json (YouTube data: 30 days). Patterns appear in dossiers and
reviews and are rebuilt every run.
"""

import json
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .concepts import concepts
from .snapshots import _parse, observations, picked_by_views
from .vidstats import calculations, iso_seconds, length_bucket, video_format

NUMERIC = {
    "duration_seconds": "length (seconds)", "title_chars": "title length (characters)",
    "title_caps_words": "ALL-CAPS words in title", "tags": "tags", "description_chars": "description length",
    "description_links": "links in description", "publish_hour_utc": "publish hour (UTC)",
    "likes_per_1k_views": "likes per 1,000 views", "comments_per_1k_views": "comments per 1,000 views",
    "channel_subscribers": "channel subscribers", "channel_age_days": "channel age at upload (days)",
    "channel_videos": "channel's video count", "cuts_per_minute": "cuts per minute",
    "first_cut_seconds": "seconds to first cut", "words_per_minute": "spoken words per minute",
    "silence_share": "share of silence", "integrated_lufs": "loudness (LUFS)", "quality": "chat quality note (0-5)",
}
BOOLEAN = {
    "title_has_number": "number in title", "title_starts_with_number": "title starts with a number",
    "title_is_question": "title is a question", "title_first_person": "first person in title (I/my/we)",
    "title_says_you": "title says you/your", "title_brackets": "brackets or | in title", "title_emoji": "emoji in title",
    "captions": "uploaded captions", "hd": "HD", "description_chapters": "chapters in description",
}
CATEGORICAL = {"length": "length band", "publish_weekday": "publish day", "channel_country": "channel country"}
MIN_GROUP = 3
MIN_AGE_DAYS = 7  # a video's first days are mostly its launch spike; views per day settles after about a week


def _analysis(ephemeral):
    out = {}
    folder = Path(ephemeral) / "analysis"
    for f in folder.glob("*.json") if folder.is_dir() else []:
        try:
            a = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        m, t = a.get("measurements") or {}, a.get("transcript") or {}
        notes = (a.get("ai_notes") or {}).get("notes") or {}
        out[a.get("video")] = {"cuts_per_minute": m.get("cuts_per_minute"), "first_cut_seconds": m.get("first_cut_seconds"),
                               "silence_share": m.get("silence_share"), "integrated_lufs": m.get("integrated_lufs"),
                               "words_per_minute": t.get("words_per_spoken_minute"), "quality": notes.get("quality")}
    return out


def _channel_uploads(ephemeral):
    """Recent upload view counts per channel, from collected channel histories."""
    views = {}
    for f in Path(ephemeral).glob("history*.json"):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for v in h.get("videos", []):
            cid = v.get("snippet", {}).get("channelId")
            try:
                views.setdefault(cid, {})[v["id"]] = int(v.get("statistics", {}).get("viewCount"))
            except (KeyError, TypeError, ValueError):
                continue
    return views


def records(ephemeral="ephemeral", audited=False):
    """Every observed video with its features, calculations and (if analyzed) measurements."""
    seen = observations(ephemeral)
    uploads = _channel_uploads(ephemeral)
    analyzed = _analysis(ephemeral)
    out = []
    for v in seen.values():
        series = v.get("views_over_time") or []
        as_of = series[-1][0] if series else None
        others = [n for vid, n in uploads.get(v["channel_id"], {}).items() if vid != v["video"]]
        calc = calculations(v.get("views"), v.get("likes"), v.get("comments"), v.get("published"), as_of,
                            v.get("channel_subscribers"), others, v.get("views_gained"), audited)
        pub, created = _parse(v.get("published")), _parse(v.get("channel_created"))
        rec = {k: v.get(k) for k in ("video", "url", "title", "channel", "channel_id", "published", "views", "likes",
                                     "comments", "channel_subscribers", "channel_country", "channel_videos", "concepts")}
        rec |= {k: x for k, x in (v.get("features") or {}).items()} | calc | (analyzed.get(v["video"]) or {})
        rec["picked_by_views"] = picked_by_views(v)
        rec["channel_age_days"] = (pub - created).days if pub and created else None
        if rec.get("duration_seconds") is None and v.get("duration"):  # snapshots taken before features existed
            rec["duration_seconds"] = iso_seconds(v["duration"])
            rec["length"] = length_bucket(rec["duration_seconds"])
        if not rec.get("format"):
            rec["format"] = video_format(rec.get("duration_seconds"), v.get("title"))
        out.append(rec)
    return out


def _median(rows, key):
    vals = [r[key] for r in rows if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)]
    return (statistics.median(vals), len(vals)) if vals else (None, 0)


def _share(rows, key):
    vals = [bool(r[key]) for r in rows if r.get(key) is not None]
    return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)


def compare(rows, measure="views_per_day"):
    """Top quarter by `measure` versus the rest. Returns notable differences, strongest first."""
    ranked = sorted((r for r in rows if isinstance(r.get(measure), (int, float))
                     and (r.get("age_days") is None or r["age_days"] >= MIN_AGE_DAYS)),
                    key=lambda r: r[measure], reverse=True)
    if len(ranked) < 2 * MIN_GROUP:
        return {"n": len(ranked), "top": [], "patterns": [],
                "note": f"need {2 * MIN_GROUP}+ videos at least {MIN_AGE_DAYS} days old with {measure}"}
    cut = max(MIN_GROUP, len(ranked) // 4)
    top, rest = ranked[:cut], ranked[cut:]
    patterns = []
    for key, label in NUMERIC.items():
        (a, na), (b, nb) = _median(top, key), _median(rest, key)
        if na >= MIN_GROUP and nb >= MIN_GROUP and a is not None and b:
            ratio = a / b if b else None
            if ratio and (ratio >= 1.25 or ratio <= 0.8):
                patterns.append((abs(ratio - 1), f"{label}: top median {_fmt(a)} vs {_fmt(b)} for the rest "
                                                 f"(n {na}/{nb})"))
    for key, label in BOOLEAN.items():
        (a, na), (b, nb) = _share(top, key), _share(rest, key)
        if na >= MIN_GROUP and nb >= MIN_GROUP and a is not None and b is not None and abs(a - b) >= 0.2:
            patterns.append((abs(a - b), f"{label}: {a:.0%} of top videos vs {b:.0%} of the rest (n {na}/{nb})"))
    for key, label in CATEGORICAL.items():
        ct, cr = Counter(r.get(key) for r in top if r.get(key)), Counter(r.get(key) for r in rest if r.get(key))
        if sum(ct.values()) >= MIN_GROUP and sum(cr.values()) >= MIN_GROUP:
            value, count = ct.most_common(1)[0]
            a, b = count / sum(ct.values()), cr.get(value, 0) / sum(cr.values())
            if a - b >= 0.2:
                patterns.append((a - b, f"{label} '{value}': {a:.0%} of top videos vs {b:.0%} of the rest"))
    hooks_top = Counter(w for r in top for w in r.get("title_hook_words") or [])
    hooks_rest = Counter(w for r in rest for w in r.get("title_hook_words") or [])
    for w, c in hooks_top.most_common(5):
        a, b = c / len(top), hooks_rest.get(w, 0) / len(rest)
        if c >= 2 and a - b >= 0.15:
            patterns.append((a - b, f"title word '{w}': {a:.0%} of top titles vs {b:.0%} of the rest"))
    patterns.sort(reverse=True)
    keep = ("title", "url", "channel", "views", "views_per_day", "views_per_subscriber", "times_channel_median",
            "channel_subscribers", "length", "age_days")
    return {"n": len(ranked), "measure": measure, "top_size": len(top),
            "top": [{k: r.get(k) for k in keep} for r in top[:8]],
            "patterns": [p for _, p in patterns[:12]],
            "caution": f"{len(top)} top vs {len(rest)} other videos from searches; patterns to test, not causes."}


def formats(rows):
    """Shorts and long-form side by side: count and median views per day (videos 7+ days old).
    Videos found only by the views-sorted search are counted but kept out of the median: they are hits by design."""
    out = {}
    for name in ("long-form", "short"):
        mine = [r for r in rows if r.get("format") == name]
        settled = [r["views_per_day"] for r in mine if not r.get("picked_by_views")
                   and isinstance(r.get("views_per_day"), (int, float))
                   and (r.get("age_days") is None or r["age_days"] >= MIN_AGE_DAYS)]
        out[name] = {"videos": len(mine), "median_views_per_day": round(statistics.median(settled), 1) if settled else None,
                     "with_views_per_day": len(settled)}
    return out


def niche(rows):
    """Top-vs-rest on long-form videos (Shorts get views differently and would swamp the comparison), the
    format split, and a separate Shorts comparison when there are enough."""
    longs = [r for r in rows if r.get("format") != "short"]
    shorts = [r for r in rows if r.get("format") == "short"]
    result = compare(longs) | {"formats": formats(rows), "compared": "long-form videos only"}
    s = compare(shorts)
    if s["patterns"]:
        result["shorts_patterns"] = s["patterns"]
    return result


def _fmt(x):
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.1f}" if isinstance(x, float) else str(x)


def run(ephemeral="ephemeral", audited=False):
    """Compute per-niche comparisons and write ephemeral/performance.json. Returns a summary line."""
    rows = records(ephemeral, audited)
    by_concept = {c["id"]: niche([r for r in rows if c["id"] in (r.get("concepts") or [])]) for c in concepts()}
    result = {"as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"), "videos": len(rows),
              "measure": "views per day since upload (simple calculation from YouTube API data)",
              "audited_metrics": audited,
              "all_niches": niche(rows), "niches": by_concept, "records": rows}
    path = Path(ephemeral) / "performance.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    with_patterns = sum(bool(v["patterns"]) for v in by_concept.values())
    return f"{len(rows)} videos; {with_patterns} niches with top-vs-rest patterns; {len(result['all_niches']['patterns'])} patterns across all niches"


def load(ephemeral="ephemeral"):
    try:
        return json.loads((Path(ephemeral) / "performance.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

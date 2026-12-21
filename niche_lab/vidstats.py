"""Facts about one YouTube video beyond views: its title, description, captions, format and topic, pulled
from fields the API already returns (no extra quota), plus simple per-video calculations from API data alone.

`features(video)` is stored with each scout record (YouTube API data: kept at most 30 days, like the rest).
`calculations(...)` are simple arithmetic on one video's public numbers, always shown next to the raw numbers.
YouTube's developer-policies guide lists "average daily views" and "increase in views" as acceptable for any API
client; those are on by default. Ratios (views per subscriber, likes and comments per 1,000 views, times the
channel's median views) are listed as allowances for audited developers, so they are computed only with
audited=True (setting youtube_audited_metrics, after YouTube approves an audit). Nothing combines them into a score.
"""

import re
import statistics
from datetime import datetime, timezone

QUESTION_WORDS = ("how", "why", "what", "when", "where", "who", "which", "can", "does", "is", "are", "will", "should")
HOOK_WORDS = ("what if", "i tested", "i tried", "i built", "i made", "i spent", "i simulated", "i let", "i asked",
              "nobody", "no one", "secret", "truth", "actually", "impossible", "every", "never", "always", "worst",
              "best", "most", "only", "real reason", "explained", "vs", "versus", "ranking", "ranked", "until")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
CHAPTER = re.compile(r"(?m)^\s*(?:\(?\d{1,2}:)?\d{1,2}:\d{2}\)?\s+\S")
URL = re.compile(r"https?://\S+")
HASHTAG = re.compile(r"(?<!\w)#\w+")


def iso_seconds(iso):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def length_bucket(seconds):
    if seconds is None:
        return None
    if seconds <= 180:
        return "short (3 min or less)"
    if seconds <= 600:
        return "3-10 min"
    if seconds <= 1200:
        return "10-20 min"
    return "over 20 min"


def video_format(seconds, text=""):
    """'short' or 'long-form'. The API has no Shorts flag: a video of a minute or less, or up to 3 minutes and
    tagged #shorts, counts as a Short. Approximate; a few vertical videos without the tag are missed."""
    if seconds is None:
        return None
    if seconds <= 60 or (seconds <= 180 and "#short" in (text or "").lower()):
        return "short"
    return "long-form"


def title_features(title):
    t = (title or "").strip()
    low = t.lower()
    words = re.findall(r"[A-Za-z0-9']+", t)
    return {
        "title_chars": len(t),
        "title_words": len(words),
        "title_has_number": bool(re.search(r"\d", t)),
        "title_starts_with_number": bool(re.match(r"\W*\d", t)),
        "title_is_question": t.endswith("?") or (bool(words) and words[0].lower() in QUESTION_WORDS),
        "title_first_person": bool(re.search(r"\b(i|i'm|i've|my|we|our)\b", low)),
        "title_says_you": bool(re.search(r"\b(you|your)\b", low)),
        "title_caps_words": sum(1 for w in words if len(w) >= 3 and w.isupper()),
        "title_brackets": bool(re.search(r"[\(\[\|]", t)),
        "title_emoji": bool(EMOJI.search(t)),
        "title_hook_words": sorted(w for w in HOOK_WORDS if re.search(r"\b" + re.escape(w) + r"\b", low)),
    }


def features(video):
    """Compact facts from one videos.list item (snippet, statistics, contentDetails, topicDetails)."""
    sn, cd = video.get("snippet", {}), video.get("contentDetails", {})
    desc = sn.get("description") or ""
    secs = iso_seconds(cd.get("duration"))
    published = sn.get("publishedAt")
    when = None
    try:
        when = datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None
    except ValueError:
        pass
    topics = [u.rsplit("/", 1)[-1].replace("_", " ") for u in (video.get("topicDetails") or {}).get("topicCategories", [])]
    return {
        **title_features(sn.get("title")),
        "duration_seconds": secs,
        "length": length_bucket(secs),
        "format": video_format(secs, (sn.get("title") or "") + " " + desc),
        "captions": cd.get("caption") == "true",
        "hd": cd.get("definition") == "hd",
        "licensed": cd.get("licensedContent"),
        "category_id": sn.get("categoryId"),
        "language": sn.get("defaultAudioLanguage") or sn.get("defaultLanguage"),
        "tags": len(sn.get("tags") or []),
        "description_chars": len(desc),
        "description_chapters": len(CHAPTER.findall(desc)) >= 3,
        "description_links": len(URL.findall(desc)),
        "description_hashtags": len(HASHTAG.findall(desc)),
        "topics": topics,
        "publish_weekday": when.strftime("%a") if when else None,
        "publish_hour_utc": when.hour if when else None,
        "thumbnail": ((sn.get("thumbnails") or {}).get("medium") or (sn.get("thumbnails") or {}).get("default") or {}).get("url"),
    }


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def calculations(views, likes, comments, published, as_of, subscribers=None, channel_recent_views=(),
                 views_gained=None, audited=False):
    """Simple per-video calculations from YouTube API data alone. Each is shown with its inputs."""
    pub, now = _parse(published), _parse(as_of) or datetime.now(timezone.utc)
    age = max((now - pub).total_seconds() / 86400, 1) if pub else None
    others = [v for v in channel_recent_views if isinstance(v, int)]
    median_other = statistics.median(others) if len(others) >= 3 else None
    out = {
        "age_days": round(age, 1) if age else None,
        "views_per_day": round(views / age, 1) if views is not None and age else None,
    }
    if views_gained and views_gained.get("days"):
        out["recent_views_per_day"] = round(views_gained["views"] / views_gained["days"], 1)
    if audited:
        out |= {
            "views_per_subscriber": round(views / subscribers, 2) if views is not None and subscribers else None,
            "likes_per_1k_views": round(likes / views * 1000, 1) if likes is not None and views else None,
            "comments_per_1k_views": round(comments / views * 1000, 2) if comments is not None and views else None,
            "channel_median_recent_views": median_other,
            "times_channel_median": round(views / median_other, 1) if views is not None and median_other else None,
        }
    return out


def _parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")) if ts else None
    except ValueError:
        return None

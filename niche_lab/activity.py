"""How newcomer channels post, whether they repeat their hits, and whether a niche's audience is still talking.

From data the lab already collects, at no extra quota:

  channel rhythm   from upload histories: uploads in the last 90 days, median days between uploads, Shorts vs
                   long-form, and how many uploads (at least 14 days old) passed the breakout view bar. One hit
                   or repeat hits says whether a newcomer found a niche or got lucky once.
  comment recency  from comment pages: how many of the fetched comments were posted in the last 30 days and
                   how old the newest is. A video still collecting comments has an audience that is still active.

Counts and plain thresholds on public fields only (no ratios of YouTube statistics, which need an audit).
Written to ephemeral/activity.json (YouTube data: deleted after 30 days like the rest).
"""

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from .concepts import concepts
from .snapshots import _parse, newcomer_breakouts, observations
from .vidstats import iso_seconds, video_format

HIT_MIN_AGE_DAYS = 14
RECENT_DAYS = 30


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def channel_rhythm(history, hit_views=20_000, now=None):
    """{channel_id: rhythm} for every channel in one collected history file."""
    now = now or _parse(history.get("as_of")) or datetime.now(timezone.utc)
    names = {c.get("id"): c for c in history.get("channels", [])}
    by_channel = {}
    for v in history.get("videos", []):
        sn = v.get("snippet", {})
        by_channel.setdefault(sn.get("channelId"), []).append(v)
    out = {}
    for cid, vids in by_channel.items():
        dated = sorted(((_parse(v.get("snippet", {}).get("publishedAt")), v) for v in vids
                        if _parse(v.get("snippet", {}).get("publishedAt"))), key=lambda x: x[0], reverse=True)
        if not dated:
            continue
        recent = dated[:11]
        gaps = [(a - b).total_seconds() / 86400 for (a, _), (b, _) in zip(recent, recent[1:])]
        old_enough = [v for when, v in dated if (now - when).days >= HIT_MIN_AGE_DAYS]
        hits = [v for v in old_enough if (_int(v.get("statistics", {}).get("viewCount")) or 0) >= hit_views]
        fmt = [video_format(iso_seconds(v.get("contentDetails", {}).get("duration")),
                            (v.get("snippet", {}).get("title") or "") + " " + (v.get("snippet", {}).get("description") or ""))
               for _, v in dated]
        ch = names.get(cid, {})
        out[cid] = {
            "channel": ch.get("snippet", {}).get("title") or vids[0].get("snippet", {}).get("channelTitle"),
            "uploads_sampled": len(dated),
            "sample_truncated": bool(ch.get("sample_truncated")),
            "first_upload_in_sample": dated[-1][0].date().isoformat(),
            "uploads_last_90_days": sum((now - when).days <= 90 for when, _ in dated),
            "median_days_between_uploads": round(statistics.median(gaps), 1) if gaps else None,
            "shorts": fmt.count("short"), "long_form": fmt.count("long-form"),
            "hits": len(hits), "hits_checked": len(old_enough), "hit_views": hit_views,
            "pattern": ("too new to judge" if not old_enough else "repeat hits" if len(hits) >= 2
                        else "one hit" if hits else "no hit yet"),
        }
    return out


def comment_recency(page, now=None):
    """How fresh one fetched comment page is."""
    now = now or _parse(page.get("as_of")) or datetime.now(timezone.utc)
    dates = [d for d in (_parse(c.get("publishedAt")) for c in page.get("comments", [])) if d]
    return {"comments": len(dates), "last_30_days": sum((now - d).days <= RECENT_DAYS for d in dates),
            "newest_days_ago": min((now - d).days for d in dates) if dates else None,
            "order": page.get("order"), "as_of": (page.get("as_of") or "")[:10]}


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def collect(ephemeral="ephemeral", goal=None, now=None):
    """Channel rhythms, comment recency and per-niche summaries."""
    goal = goal or {}
    hit_views = goal.get("breakout_views", 20_000)
    channels, comments = {}, {}
    for f in sorted(Path(ephemeral).glob("history*.json")):
        h = _load(f)
        if h:
            channels |= channel_rhythm(h, hit_views, now)
    for f in sorted(Path(ephemeral).glob("comments-*.json")):
        page = _load(f)
        if page and page.get("video"):
            comments[page["video"]] = comment_recency(page, now)
    seen = observations(ephemeral)
    niches = {}
    for c in concepts():
        hits = newcomer_breakouts(seen, c["id"], goal.get("newcomer_max_subscribers", 10_000),
                                  goal.get("newcomer_max_channel_age_days", 365), hit_views)
        newcomers = []
        for cid in dict.fromkeys(h["channel_id"] for h in hits):
            if cid in channels:
                newcomers.append({"channel_id": cid} | channels[cid])
        gaps = [n["median_days_between_uploads"] for n in newcomers if n["median_days_between_uploads"] is not None]
        mine = [comments[v["video"]] | {"video": v["video"], "title": v.get("title"), "url": v.get("url")}
                for v in seen.values() if c["id"] in v["concepts"] and v["video"] in comments
                and comments[v["video"]]["comments"]]
        niches[c["id"]] = {
            "newcomer_channels": newcomers,
            "newcomer_median_days_between_uploads": round(statistics.median(gaps), 1) if gaps else None,
            "newcomers_with_repeat_hits": sum(n["pattern"] == "repeat hits" for n in newcomers),
            "comment_videos": mine,
            "comments_fetched": sum(m["comments"] for m in mine),
            "comments_last_30_days": sum(m["last_30_days"] for m in mine),
        }
    return {"as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hit_views": hit_views,
            "channels": channels, "comments": comments, "niches": niches}


def run(ephemeral="ephemeral", goal=None):
    data = collect(ephemeral, goal)
    (Path(ephemeral) / "activity.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    repeat = sum(n["newcomers_with_repeat_hits"] for n in data["niches"].values())
    return (f"{len(data['channels'])} channel rhythms ({repeat} newcomers with repeat hits), "
            f"{len(data['comments'])} comment pages checked for recency")


def load(ephemeral="ephemeral"):
    return _load(Path(ephemeral) / "activity.json") or {}

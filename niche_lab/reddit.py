"""Reddit as a demand source: what people discuss, ask for and share about each niche.

Per concept, one keyword search over the last month (top posts) gives:
  posts             how many posts matched (up to 100 per search) and their median score and comments
  communities       which subreddits they came from, with each community's subscriber count
  questions         posts asking something ("how", "why", "?", ELI5): curiosity a video could answer
  requests          posts asking for explanations, videos or recommendations
  youtube_shared    YouTube links people posted about the topic, with the post's score: which videos travel

Needs approved Reddit API access: Reddit has no self-serve access (Responsible Builder Policy); request it with
Reddit's form, describing this use honestly. Reddit's pages say research outside its Reddit for Researchers program
is not allowed and use for a monetised business counts as commercial (separate agreement), so only apply for a use
Reddit approves. Keys in .env: REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USERNAME. App-only OAuth, about one
request per concept per run (free limit: 100 per minute). Only counts, titles and links are stored, never post or
comment bodies, and the file is deleted after 48 hours (Reddit's recommendation), so removed posts don't linger.
"""

import base64
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .concepts import concepts

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API = "https://oauth.reddit.com"
QUESTION = re.compile(r"\?\s*$|^(how|why|what|when|where|who|which|is|are|can|does|do|eli5)\b", re.I)
REQUEST = re.compile(r"(any|good|best) (video|youtube|channel|documentary|explanation)|recommend|eli5|explain like|"
                     r"looking for (a )?(video|explanation|channel)|is there (a|any) (video|channel)", re.I)
YOUTUBE = re.compile(r"(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})")


class RedditError(Exception):
    pass


def _user_agent():
    user = os.getenv("REDDIT_USERNAME", "").strip() or "unknown"
    return f"windows:niche-lab:0.6 (by /u/{user})"


def _request(url, data=None, headers=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": _user_agent(), **(headers or {})},
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), {}
    except (OSError, ValueError):
        return 0, {}, {}


class Reddit:
    def __init__(self, client_id=None, secret=None, transport=_request, pause=1.0):
        self.client_id = client_id or os.getenv("REDDIT_CLIENT_ID", "")
        self.secret = secret or os.getenv("REDDIT_CLIENT_SECRET", "")
        if not self.client_id or not self.secret:
            raise RedditError("REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET not set")
        self.transport, self.pause, self.token, self.requests = transport, pause, None, 0

    def _auth(self):
        basic = base64.b64encode(f"{self.client_id}:{self.secret}".encode()).decode()
        code, _, data = self.transport(TOKEN_URL, urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
                                       {"Authorization": "Basic " + basic,
                                        "Content-Type": "application/x-www-form-urlencoded"})
        if code != 200 or not data.get("access_token"):
            raise RedditError(f"Reddit sign-in failed (HTTP {code}); check the app keys and that API access is approved")
        self.token = data["access_token"]

    def get(self, path, params):
        if not self.token:
            self._auth()
        time.sleep(self.pause if self.requests else 0)
        self.requests += 1
        code, headers, data = self.transport(f"{API}{path}?{urllib.parse.urlencode(params)}", None,
                                             {"Authorization": "bearer " + self.token})
        if code == 429:
            raise RedditError("Reddit rate limit reached; stopping until the next run")
        if code != 200:
            raise RedditError(f"Reddit returned HTTP {code} for {path}")
        return data

    def search(self, query, period="month", limit=100):
        data = self.get("/search", {"q": query, "sort": "top", "t": period, "limit": limit, "type": "link",
                                    "raw_json": 1})
        posts = [c.get("data", {}) for c in data.get("data", {}).get("children", [])]
        return posts, bool(data.get("data", {}).get("after"))


def summarize(posts, more=False):
    """Counts and examples from one search; no post bodies are kept."""
    scores = [p.get("score", 0) for p in posts]
    comments = [p.get("num_comments", 0) for p in posts]
    subs = Counter(p.get("subreddit") for p in posts if p.get("subreddit"))
    sizes = {p.get("subreddit"): p.get("subreddit_subscribers") for p in posts if p.get("subreddit")}

    def brief(p):
        return {"title": p.get("title", "")[:200], "score": p.get("score"), "comments": p.get("num_comments"),
                "subreddit": p.get("subreddit"), "url": "https://www.reddit.com" + p.get("permalink", "")}
    questions = [brief(p) for p in posts if QUESTION.search(p.get("title", ""))]
    requests = [brief(p) for p in posts if REQUEST.search(p.get("title", "") + " " + p.get("selftext", "")[:500])]
    shared = []
    for p in posts:
        m = YOUTUBE.search((p.get("url") or "") + " " + (p.get("selftext") or "")[:2000])
        if m:
            shared.append(brief(p) | {"youtube_video": m.group(1)})
    return {
        "posts": len(posts), "more_than_shown": more,
        "median_score": statistics.median(scores) if scores else None,
        "median_comments": statistics.median(comments) if comments else None,
        "communities": [{"name": n, "posts": c, "subscribers": sizes.get(n)} for n, c in subs.most_common(8)],
        "questions": sorted(questions, key=lambda x: -(x["score"] or 0))[:8],
        "requests": sorted(requests, key=lambda x: -(x["score"] or 0))[:8],
        "youtube_shared": sorted(shared, key=lambda x: -(x["score"] or 0))[:10],
    }


def run(ephemeral="ephemeral", client=None, items=None, log=print):
    """One search per concept. Returns a summary line; details in ephemeral/reddit.json."""
    client = client or Reddit()
    items = items if items is not None else concepts()
    out = {}
    for c in items:
        try:
            posts, more = client.search(c["research_query"])
            out[c["id"]] = summarize(posts, more) | {"query": c["research_query"]}
        except RedditError as exc:
            log(f"    reddit stopped at {c['id']}: {exc}")
            break
    path = Path(ephemeral) / "reddit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "period": "last month, top posts", "concepts": out}, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    return (f"{len(out)}/{len(items)} concepts searched, {sum(v['posts'] for v in out.values())} posts, "
            f"{sum(len(v['youtube_shared']) for v in out.values())} YouTube links shared ({client.requests} requests)")


def load(ephemeral="ephemeral"):
    try:
        return json.loads((Path(ephemeral) / "reddit.json").read_text(encoding="utf-8")).get("concepts", {})
    except (OSError, ValueError):
        return {}

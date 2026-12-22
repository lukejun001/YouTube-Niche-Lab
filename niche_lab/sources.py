from datetime import date, datetime, timedelta, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote
from urllib.error import HTTPError, URLError
import json, os, time, re, gzip


class SourceError(Exception):
    pass


def safe_google_error(error):
    # Only allowlisted reason codes, never raw response messages or URLs.
    label = "HTTP " + str(error.code)
    try:
        obj = json.loads(error.read(65536)).get("error", {})
        reasons = [x.get("reason") for x in obj.get("errors", []) if isinstance(x, dict)]
        reasons += [x.get("reason") for x in obj.get("details", []) if isinstance(x, dict)]
        allowed = {
            "API_KEY_INVALID",
            "API_KEY_SERVICE_BLOCKED",
            "API_KEY_HTTP_REFERRER_BLOCKED",
            "API_KEY_IP_ADDRESS_BLOCKED",
            "SERVICE_DISABLED",
            "CONSUMER_INVALID",
            "API_KEY_EXPIRED",
            "accessNotConfigured",
            "keyInvalid",
            "quotaExceeded",
            "dailyLimitExceeded",
            "rateLimitExceeded",
            "forbidden",
            "badRequest",
            "invalidParameter",
            "invalidFilters",
            "required",
            "invalidValue",
            "ipRefererBlocked",
            "billingNotActive",
            "youtubeSignupRequired",
            "incompatibleParameters",
        }
        codes = list(dict.fromkeys(x for x in reasons if isinstance(x, str) and x in allowed))
        if codes:
            label += " (" + ", ".join(codes) + ")"
    except (ValueError, TypeError, AttributeError, OSError):
        pass
    return label


def get_json(url, params=None, timeout=12):
    if params:
        url += "?" + urlencode(params)
    req = Request(
        url,
        headers={
            "User-Agent": os.getenv("NICHE_USER_AGENT", "NicheLab/0.2 (research prototype)"),
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    for attempt in range(2):
        try:
            with urlopen(req, timeout=timeout) as response:
                raw = response.read(8_000_000)
                if response.headers.get("Content-Encoding", "").lower() == "gzip" or raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                obj = json.loads(raw)
                if not isinstance(obj, dict):
                    raise ValueError("Unexpected payload")
                return obj
        except HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt:
                raise SourceError(
                    safe_google_error(e)
                    if url.startswith("https://www.googleapis.com/youtube/v3/")
                    else "HTTP " + str(e.code)
                ) from None
        except (URLError, TimeoutError, OSError, ValueError):
            if attempt:
                raise SourceError("Network or invalid JSON response") from None
        time.sleep(1)


class Wikimedia:
    def __init__(self, transport=get_json):
        self.transport = transport

    def collect(self, article, today=None):
        end = (today or date.today()) - timedelta(days=3)
        start = end - timedelta(days=55)
        url = (
            "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
            + quote(article.replace(" ", "_"), safe="")
            + "/daily/"
            + start.strftime("%Y%m%d")
            + "/"
            + end.strftime("%Y%m%d")
        )
        data = self.transport(url)
        values = {
            r["timestamp"][:8]: r["views"]
            for r in data.get("items", [])
            if isinstance(r.get("views"), int) and r["views"] >= 0 and isinstance(r.get("timestamp"), str)
        }
        days = [(start + timedelta(days=i)).strftime("%Y%m%d") for i in range(56)]
        a = [values[k] for k in days[:28] if k in values]
        b = [values[k] for k in days[28:] if k in values]
        if min(len(a), len(b)) < 24:
            raise SourceError("Insufficient daily coverage")
        prior = sum(a) / len(a)
        recent = sum(b) / len(b)
        return {
            "source": "wikimedia",
            "url": url,
            "article": article,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "prior_daily": round(prior, 2),
            "recent_daily": round(recent, 2),
            "momentum": round(recent / prior - 1, 4) if prior else None,
            "days": [len(a), len(b)],
            "scope": "subject-level readership; not YouTube demand",
        }


class HackerNews:
    def __init__(self, transport=get_json):
        self.transport = transport

    def collect(self, query, now=None):
        now = now or datetime.now(timezone.utc)
        base = "https://hn.algolia.com/api/v1/search_by_date"
        counts = []
        for lo, hi in ((56, 28), (28, 0)):
            start = int((now - timedelta(days=lo)).timestamp())
            end = int((now - timedelta(days=hi)).timestamp())
            r = self.transport(
                base,
                {
                    "query": query,
                    "tags": "story",
                    "numericFilters": f"created_at_i>={start},created_at_i<{end}",
                    "hitsPerPage": 1,
                },
            )
            if not isinstance(r.get("nbHits"), int):
                raise SourceError("Missing count")
            counts.append(r["nbHits"])
        return {
            "source": "hn-algolia",
            "url": base,
            "query": query,
            "as_of": now.isoformat(),
            "prior_stories": counts[0],
            "recent_stories": counts[1],
            "scope": "technology-oriented discussion; search-index proxy",
        }


class YouTube:
    base = "https://www.googleapis.com/youtube/v3/"

    def __init__(self, key, transport=get_json, budget=5):
        if not key:
            raise ValueError("YOUTUBE_API_KEY required")
        if not 1 <= budget <= 100:
            raise ValueError("Invalid search budget")
        self.key = key
        self.transport = transport
        self.budget = budget
        self.used = 0

    def call(self, endpoint, params):
        return self.transport(self.base + endpoint, {**params, "key": self.key})

    def search(self, query, days=90, pages=1, order="date", language=None, duration=None):
        if order not in ("date", "relevance", "viewCount"):
            raise ValueError("Invalid order")
        if duration not in (None, "short", "medium", "long"):
            raise ValueError("Invalid duration")
        before = self.used
        if not 1 <= days <= 365 or not 1 <= pages <= 10:
            raise ValueError("Invalid limits")
        ids = []
        token = None
        for _ in range(pages):
            if self.used >= self.budget:
                break
            params = {
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": 50,
                "publishedAfter": (datetime.now(timezone.utc) - timedelta(days=days))
                .isoformat()
                .replace("+00:00", "Z"),
                "order": order,
            }
            if language:  # ISO 639-1; YouTube favours results in this language
                params["relevanceLanguage"] = language
            if duration:  # YouTube's bands: short under 4 minutes, medium 4-20, long over 20
                params["videoDuration"] = duration
            if token:
                params["pageToken"] = token
            self.used += 1
            response = self.call("search", params)
            ids.extend(r["id"]["videoId"] for r in response.get("items", []) if r.get("id", {}).get("videoId"))
            token = response.get("nextPageToken")
            if not token:
                break
        ids = list(dict.fromkeys(ids))
        videos = []
        channels = {}
        for i in range(0, len(ids), 50):
            videos.extend(
                self.call("videos", {"part": "snippet,statistics,contentDetails,topicDetails", "id": ",".join(ids[i : i + 50])}).get(
                    "items", []
                )
            )
        cids = list(
            dict.fromkeys(
                v.get("snippet", {}).get("channelId") for v in videos if v.get("snippet", {}).get("channelId")
            )
        )
        for i in range(0, len(cids), 50):
            for c in self.call("channels", {"part": "snippet,statistics", "id": ",".join(cids[i : i + 50])}).get(
                "items", []
            ):
                channels[c["id"]] = c
        return {
            "query": query,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "search_pages_used": self.used - before,
            "order": order,
            "duration": duration,
            "more_results": bool(token),
            "budget_exhausted": bool(token and self.used >= self.budget),
            "videos": videos,
            "channels": channels,
            "scope": "recent search sample; raw API evidence, not a census",
        }

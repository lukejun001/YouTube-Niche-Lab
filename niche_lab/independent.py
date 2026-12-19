"""Keyless sources for questions and credible script research; not YouTube demand."""

from datetime import date, datetime, timedelta, timezone
from .sources import get_json, SourceError
import os, time
from urllib.parse import urlencode


class Questions:
    def __init__(self, transport=get_json, sleep=time.sleep):
        self.transport = transport
        self.sleep = sleep

    def collect(self, site, query, now=None):
        now = now or datetime.now(timezone.utc)
        base = "https://api.stackexchange.com/2.3/search/advanced"
        params = {
            "site": site,
            "q": query,
            "sort": "relevance",
            "order": "desc",
            "pagesize": 10,
            "fromdate": int((now - timedelta(days=365)).timestamp()),
        }
        data = self.transport(base, params)
        if isinstance(data.get("backoff"), int) and data["backoff"] > 0:
            self.sleep(min(data["backoff"], 60))
            if data["backoff"] > 60:
                raise SourceError("Stack Exchange long backoff")
        if "items" not in data or "error_id" in data:
            raise SourceError("Stack Exchange error")
        return {
            "source": "stackexchange",
            "url": base + "?" + urlencode(params),
            "site": site,
            "query": query,
            "as_of": now.isoformat(),
            "scope": "sample of questions, not market demand; question text is not licensed for unrestricted reuse",
            "quota_remaining": data.get("quota_remaining"),
            "questions": [
                {
                    k: x[k]
                    for k in ("title", "link", "creation_date", "answer_count", "view_count", "content_license")
                    if k in x
                }
                for x in data["items"]
            ],
        }


class Crossref:
    def __init__(self, transport=get_json):
        self.transport = transport

    def collect(self, query, today=None):
        today = today or date.today()
        base = "https://api.crossref.org/works"
        params = {
            "query.bibliographic": query,
            "filter": "from-pub-date:" + str(today - timedelta(days=730)) + ",until-pub-date:" + str(today),
            "rows": 5,
            "select": "DOI,title,published,type,URL",
        }
        if os.getenv("CROSSREF_MAILTO"):
            params["mailto"] = os.environ["CROSSREF_MAILTO"]
        data = self.transport(base, params).get("message", {})
        if "items" not in data:
            raise SourceError("Crossref missing results")
        return {
            "source": "crossref",
            "query": query,
            "as_of": today.isoformat(),
            "scope": "bibliographic research leads, not popularity or verified findings; read original work and verify rights",
            "works": [{k: x[k] for k in ("DOI", "title", "published", "type", "URL") if k in x} for x in data["items"]],
        }

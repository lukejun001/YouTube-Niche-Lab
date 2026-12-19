"""Keyless interest signals per concept, outside YouTube: Wikipedia readership (recent vs prior 28 days) for the
concept's article and Hacker News story counts for its research query. Interest in a subject, not YouTube
demand: they help rank what to probe and explain an idea, and never pass a gate on their own.
Written to output/signals.json (not YouTube data, so no 30-day limit).
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .concepts import concepts
from .discovery import articles_for
from .sources import HackerNews, SourceError, Wikimedia


def collect(output="output", store="state/discovery", wiki=None, hn=None, items=None, opener=None, pause=0.2):
    items = items if items is not None else concepts()
    wiki, hn = wiki or Wikimedia(), hn or HackerNews()
    kwargs = {"cache": Path(store) / "articles.json"} | ({"opener": opener} if opener else {})
    titles = articles_for(items, **kwargs)
    out, errors = {}, 0
    for c in items:
        row = {"article": titles.get("concept:" + c["id"])}
        if row["article"]:
            try:
                w = wiki.collect(row["article"])
                row["wikipedia"] = {k: w[k] for k in ("prior_daily", "recent_daily", "momentum", "url")}
            except SourceError as exc:
                row["wikipedia_error"] = str(exc)[:120]
                errors += 1
        try:
            h = hn.collect(c["research_query"])
            row["hacker_news"] = {k: h[k] for k in ("prior_stories", "recent_stories")}
        except SourceError as exc:
            row["hn_error"] = str(exc)[:120]
            errors += 1
        out[c["id"]] = row
        time.sleep(pause)
    path = Path(output) / "signals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "scope": "subject interest outside YouTube; not YouTube demand", "concepts": out},
                               indent=2, ensure_ascii=False), encoding="utf-8")
    return f"{sum('wikipedia' in r for r in out.values())}/{len(out)} concepts with Wikipedia readership, " \
           f"{sum('hacker_news' in r for r in out.values())} with Hacker News counts, {errors} source errors"


def load(output="output"):
    path = Path(output) / "signals.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("concepts", {})
    except (OSError, ValueError):
        return {}

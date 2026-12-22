"""The scout's long-video search: planned every run, within the daily quota, and kept out of typical figures."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from niche_lab.concepts import concepts
from niche_lab.markets import english_baseline
from niche_lab.performance import formats, records
from niche_lab.scout import plan_searches, scout, write_scout
from niche_lab.snapshots import observations
from niche_lab.sources import YouTube

C = {"query_a": "first wording", "query_b": "second wording"}


class Recorder:
    """Stands in for YouTube and remembers each search."""

    def __init__(self, budget=100):
        self.used, self.budget, self.calls = 0, budget, []

    def search(self, query, **kw):
        self.used += 1
        self.calls.append((query, kw["order"], kw["duration"]))
        return {"as_of": "2026-12-22T00:00:00+00:00", "more_results": False, "videos": [], "channels": {}}


class PlanTests(unittest.TestCase):
    def test_every_turn_searches_long_videos_first(self):
        for turn in range(12):
            plan = plan_searches(C, turn)
            self.assertIn(plan[0][2], ("medium", "long"))
            self.assertEqual(plan[0][1], "viewCount")
            self.assertEqual(plan[1], ("first wording", "relevance", None))

    def test_four_turns_cover_both_bands_and_wordings(self):
        seen = {(plan_searches(C, t)[0][0], plan_searches(C, t)[0][2]) for t in range(4)}
        self.assertEqual(len(seen), 4)

    def test_any_twelve_concepts_fit_the_default_budget(self):
        for start in range(12):
            self.assertLessEqual(sum(len(plan_searches(C, start + i)) for i in range(12)), 28)
            self.assertLessEqual(sum(len(plan_searches(C, start + i)) for i in range(10)), 24)  # CI's pass

    def test_scout_rotates_by_day_and_continues_across_passes(self):
        a, b, c = Recorder(), Recorder(), Recorder()
        scout(a, limit=2, extra=0, today=date(2026, 12, 22))
        scout(b, limit=1, offset=1, extra=0, today=date(2026, 12, 22))
        scout(c, limit=2, extra=0, today=date(2026, 12, 23))
        self.assertEqual(a.calls[-len(b.calls):], b.calls)
        self.assertNotEqual(a.calls[0], c.calls[0])

    def test_report_names_the_length_band(self):
        r = scout(Recorder(), limit=1, extra=0, today=date(2026, 12, 22))
        band = r["concepts"][0]["youtube"][0]["duration"]
        with tempfile.TemporaryDirectory() as d:
            write_scout(r, Path(d, "s.html"))
            self.assertIn(f"viewCount, {band} videos", Path(d, "s.html").read_text(encoding="utf-8"))


class ClientTests(unittest.TestCase):
    def test_duration_reaches_youtube_only_when_asked(self):
        sent = []
        yt = YouTube("k", transport=lambda url, params: sent.append(params) or {})
        yt.search("q", duration="long")
        yt.search("q")
        self.assertEqual(sent[0]["videoDuration"], "long")
        self.assertNotIn("videoDuration", sent[1])
        with self.assertRaises(ValueError):
            yt.search("q", duration="huge")


class TypicalFigureTests(unittest.TestCase):
    def test_hits_found_by_views_do_not_raise_the_median(self):
        cid = concepts()[0]["id"]
        now = datetime.now(timezone.utc)
        published = (now - timedelta(days=10)).isoformat()

        def entry(order, videos):
            return {"status": "ok", "order": order, "as_of": now.isoformat(), "channels": {}, "videos": [
                {"id": i, "snippet": {"title": i, "channelId": "c" + i, "publishedAt": published},
                 "statistics": {"viewCount": str(n)}, "contentDetails": {"duration": "PT12M"}} for i, n in videos]}

        report = {"as_of": now.isoformat(), "concepts": [{"concept": {"id": cid}, "youtube": [
            entry("viewCount", [("hit", 1_000_000), ("both", 200)]), entry("relevance", [("both", 200), ("plain", 100)])]}]}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "scout.json").write_text(json.dumps(report), encoding="utf-8")
            seen, rows = observations(d), records(d)
        self.assertEqual(seen["both"]["search_orders"], ["relevance", "viewCount"])
        base = english_baseline(seen, cid)
        self.assertEqual(base["videos"], 2)
        self.assertLess(base["median_views_per_day"], 25)
        f = formats(rows)["long-form"]
        self.assertEqual((f["videos"], f["with_views_per_day"]), (3, 2))
        self.assertLess(f["median_views_per_day"], 25)


if __name__ == "__main__":
    unittest.main()

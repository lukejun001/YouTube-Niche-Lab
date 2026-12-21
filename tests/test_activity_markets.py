"""Shorts vs long-form, newcomer upload rhythm, comment recency and other-language market probes."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")

from niche_lab import activity, markets, performance, tasks  # noqa: E402
from niche_lab.vidstats import video_format  # noqa: E402
from tests.test_ideas import HID, make_lab  # noqa: E402
from tests.test_stages import CID, iso, write_snapshots  # noqa: E402

NOW = datetime.now(timezone.utc)


def upload(vid, days_ago, views, seconds=600, title="t"):
    return {"id": vid, "snippet": {"channelId": "UCsmall", "channelTitle": "Small", "title": title,
                                   "publishedAt": iso(days_ago)},
            "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": f"PT{seconds}S"}}


class FormatTests(unittest.TestCase):
    def test_shorts_are_guessed_from_length_and_tag(self):
        self.assertEqual(video_format(45), "short")
        self.assertEqual(video_format(150, "Wow #Shorts"), "short")
        self.assertEqual(video_format(150, "a normal video"), "long-form")
        self.assertEqual(video_format(900), "long-form")
        self.assertIsNone(video_format(None))

    def test_comparison_uses_long_form_and_reports_both_formats(self):
        rows = [{"format": "long-form", "views_per_day": 1000 - i * 50, "age_days": 30, "captions": i < 3}
                for i in range(8)]
        rows += [{"format": "short", "views_per_day": 90000, "age_days": 30, "captions": False} for _ in range(4)]
        result = performance.niche(rows)
        self.assertEqual(result["n"], 8)  # the Shorts' huge views per day do not take over the top quarter
        self.assertEqual(result["formats"]["short"]["videos"], 4)
        self.assertEqual(result["formats"]["long-form"]["median_views_per_day"], 825.0)
        self.assertTrue(all(t["views_per_day"] < 90000 for t in result["top"]))


class ActivityTests(unittest.TestCase):
    def test_channel_rhythm_counts_hits_and_gaps(self):
        history = {"as_of": NOW.isoformat(), "channels": [{"id": "UCsmall", "snippet": {"title": "Small"}}],
                   "videos": [upload("v1", 3, 90000), upload("v2", 17, 40000), upload("v3", 31, 25000),
                              upload("v4", 45, 800, seconds=40), upload("v5", 200, 100)]}
        r = activity.channel_rhythm(history, 20_000)["UCsmall"]
        self.assertEqual(r["hits"], 2)  # v1 is too new to count
        self.assertEqual(r["hits_checked"], 4)
        self.assertEqual(r["pattern"], "repeat hits")
        self.assertEqual(r["uploads_last_90_days"], 4)
        self.assertEqual(r["median_days_between_uploads"], 14.0)
        self.assertEqual((r["shorts"], r["long_form"]), (1, 4))

    def test_comment_recency(self):
        page = {"video": "x", "as_of": NOW.isoformat(), "order": "relevance",
                "comments": [{"publishedAt": iso(2)}, {"publishedAt": iso(20)}, {"publishedAt": iso(400)}]}
        r = activity.comment_recency(page)
        self.assertEqual((r["comments"], r["last_30_days"], r["newest_days_ago"]), (3, 2, 2))

    def test_niche_summary_links_breakout_channels_and_comments(self):
        with tempfile.TemporaryDirectory() as d:
            write_snapshots(d)
            Path(d, "history-UCsmall.json").write_text(json.dumps({
                "as_of": NOW.isoformat(), "channels": [{"id": "UCsmall", "snippet": {"title": "Small"}}],
                "videos": [upload("v2", 17, 40000), upload("v3", 31, 25000)]}), encoding="utf-8")
            Path(d, "comments-bbbbbbbbbbb.json").write_text(json.dumps({
                "video": "bbbbbbbbbbb", "as_of": NOW.isoformat(), "comments": [{"publishedAt": iso(1)}]}),
                encoding="utf-8")
            activity.run(d)
            n = activity.load(d)["niches"][CID]
        self.assertEqual([c["channel_id"] for c in n["newcomer_channels"]], ["UCsmall"])
        self.assertEqual(n["newcomers_with_repeat_hits"], 1)
        self.assertEqual((n["comments_fetched"], n["comments_last_30_days"]), (1, 1))


class FakeClient:
    def __init__(self):
        self.calls = []

    def search(self, query, days=90, pages=1, order="date", language=None):
        self.calls.append((query, language))
        ch = {"UCnew": {"snippet": {"publishedAt": iso(100)}, "statistics": {"subscriberCount": "2000"}}}
        vids = [{"id": "zzzzzzzzzzz", "snippet": {"title": "Simulación", "channelId": "UCnew", "channelTitle": "Nuevo",
                                                  "publishedAt": iso(30), "defaultAudioLanguage": "es-419"},
                 "statistics": {"viewCount": "60000"}, "contentDetails": {"duration": "PT9M"}}]
        return {"as_of": NOW.isoformat(), "videos": vids, "channels": ch, "more_results": True}


class MarketTests(unittest.TestCase):
    def test_queries_are_validated_and_missing_ones_listed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "q.json")
            with self.assertRaises(ValueError):
                markets.save_queries({CID: {"xx": "hola mundo"}}, path)
            with self.assertRaises(ValueError):
                markets.save_queries({"no-such-niche": {"es": "hola mundo"}}, path)
            with self.assertRaises(ValueError):
                markets.save_queries({CID: {"es": "x"}}, path)
            self.assertEqual(markets.save_queries({CID: {"es": "simulación de cooperación"}}, path), 1)
            self.assertNotIn(CID, markets.missing(["es"], path))
            self.assertIn(CID, markets.missing(["es", "pt"], path))
        with self.assertRaises(ValueError):
            markets.check_languages(["es", "klingon"])

    def test_run_probes_rotates_and_drops_old_results(self):
        with tempfile.TemporaryDirectory() as d:
            q = Path(d, "q.json")
            markets.save_queries({CID: {"es": "simulación de cooperación", "pt": "simulação de cooperação"}}, q)
            old = {"concept": CID, "language": "de", "query": "x", "as_of": (NOW - timedelta(days=40)).isoformat()}
            Path(d, "markets.json").write_text(json.dumps({"probes": [old]}), encoding="utf-8")
            client = FakeClient()
            markets.run(d, client, ["es", "pt"], 1, queries_path=q)
            markets.run(d, client, ["es", "pt"], 1, queries_path=q)
            data = markets.load(d)
        self.assertEqual([c[1] for c in client.calls], ["es", "pt"])  # second run takes the pair not yet probed
        self.assertEqual(len(data["probes"]), 2)  # the 40-day-old probe is gone
        es = markets.for_concept(data, CID)[0]
        self.assertEqual((es["language"], es["in_language"], es["newcomer_breakout_count"]), ("es", 1, 1))


class TaskTests(unittest.TestCase):
    def test_translate_task_stores_searches_and_dossier_shows_new_sections(self):
        with tempfile.TemporaryDirectory() as d:
            lab = make_lab(d)
            ids = [t for t, _ in tasks.queue(lab)]
            tid = next(t for t in ids if t.startswith("translate_queries:"))
            text, _ = tasks.describe(lab, tid)
            self.assertIn("Spanish", text)
            todo = markets.missing(lab.languages(), lab.queries)[:8]
            queries = {c: {x: f"busqueda {c} {x}" for x in lab.languages()} for c in todo}
            tasks.submit(lab, tid, {"queries": queries, "reviewer": "test"})
            self.assertEqual(markets.load_queries(lab.queries)[todo[0]]["es"], f"busqueda {todo[0]} es")
            dossier = (lab.output / "ideas" / f"{CID}.md").read_text(encoding="utf-8")
        for heading in ("How the newcomer channels post", "Is the audience still active?", "Other languages"):
            self.assertIn(heading, dossier)
        self.assertTrue(HID)


if __name__ == "__main__":
    unittest.main()

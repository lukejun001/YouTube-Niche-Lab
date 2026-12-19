"""Video features, policy-gated calculations, top-vs-rest patterns, and the Reddit source."""

import json
import os
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")

from niche_lab import performance, reddit, snapshots, vidstats  # noqa: E402


class FeatureTests(unittest.TestCase):
    def test_features_from_one_api_item(self):
        item = {"snippet": {"title": "What If Every Country Was Sized By Its MONEY? (2026)", "publishedAt": "2026-11-02T15:00:00Z",
                            "description": "0:00 Intro\n1:20 Part one\n4:05 Part two\nhttps://a.example #maps #econ",
                            "tags": ["a", "b"], "categoryId": "27", "defaultAudioLanguage": "en",
                            "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/x/mqdefault.jpg"}}},
                "contentDetails": {"duration": "PT12M5S", "caption": "true", "definition": "hd"},
                "topicDetails": {"topicCategories": ["https://en.wikipedia.org/wiki/Society"]}}
        f = vidstats.features(item)
        self.assertEqual(f["duration_seconds"], 725)
        self.assertEqual(f["length"], "10-20 min")
        self.assertTrue(f["title_is_question"])
        self.assertTrue(f["title_has_number"])
        self.assertEqual(f["title_caps_words"], 1)
        self.assertIn("what if", f["title_hook_words"])
        self.assertTrue(f["description_chapters"])
        self.assertEqual((f["description_links"], f["description_hashtags"]), (1, 2))
        self.assertTrue(f["captions"])
        self.assertEqual(f["topics"], ["Society"])
        self.assertEqual(f["publish_weekday"], "Mon")

    def test_ratios_only_when_audited(self):
        plain = vidstats.calculations(10000, 500, 40, "2026-12-01T00:00:00Z", "2026-12-11T00:00:00Z", 2000, [100, 200, 300])
        self.assertEqual(plain["views_per_day"], 1000.0)
        self.assertNotIn("views_per_subscriber", plain)
        self.assertNotIn("times_channel_median", plain)
        full = vidstats.calculations(10000, 500, 40, "2026-12-01T00:00:00Z", "2026-12-11T00:00:00Z", 2000,
                                     [100, 200, 300], audited=True)
        self.assertEqual(full["views_per_subscriber"], 5.0)
        self.assertEqual(full["likes_per_1k_views"], 50.0)
        self.assertEqual(full["times_channel_median"], 50.0)


class CompareTests(unittest.TestCase):
    def test_top_quarter_patterns(self):
        rows = []
        for i in range(12):
            top = i < 3
            rows.append({"title": f"v{i}", "url": "u", "views_per_day": 1000 - i * 10 if top else 50 - i,
                         "duration_seconds": 900 if top else 300, "title_is_question": top, "length": "10-20 min" if top else "3-10 min",
                         "title_hook_words": ["what if"] if top else []})
        r = performance.compare(rows)
        text = " ".join(r["patterns"])
        self.assertEqual(r["top_size"], 3)
        self.assertIn("length (seconds): top median 900", text)
        self.assertIn("title is a question: 100% of top videos vs 0%", text)
        self.assertIn("'10-20 min'", text)
        self.assertIn("'what if'", text)
        self.assertEqual(performance.compare(rows[:4])["patterns"], [])  # too few to compare

    def test_run_on_snapshots(self):
        from tests.test_stages import write_snapshots
        with tempfile.TemporaryDirectory() as d:
            write_snapshots(d)
            summary = performance.run(d)
            data = performance.load(d)
        self.assertIn("5 videos", summary)
        self.assertFalse(data["audited_metrics"])
        rec = next(r for r in data["records"] if r["video"] == "aaaaaaaaaaa")
        self.assertIn("views_per_day", rec)
        self.assertIn("recent_views_per_day", rec)
        self.assertNotIn("views_per_subscriber", rec)


class RedditTests(unittest.TestCase):
    def test_search_summary_and_auth(self):
        calls = []

        def transport(url, data=None, headers=None, timeout=20):
            calls.append((url, headers))
            if "access_token" in url:
                return 200, {}, {"access_token": "tok"}
            posts = [{"title": "Why do cities grow where they do?", "score": 900, "num_comments": 120, "subreddit": "geography",
                      "subreddit_subscribers": 2_000_000, "permalink": "/r/geography/1", "url": "https://youtu.be/abcdefghijk"},
                     {"title": "Any good video explaining trade routes?", "score": 40, "num_comments": 12,
                      "subreddit": "AskHistorians", "subreddit_subscribers": 2_500_000, "permalink": "/r/x/2",
                      "url": "https://reddit.com/r/x/2", "selftext": "please"}]
            return 200, {}, {"data": {"children": [{"data": p} for p in posts], "after": "t3_x"}}
        client = reddit.Reddit("id", "secret", transport=transport, pause=0)
        with tempfile.TemporaryDirectory() as d:
            line = reddit.run(d, client, [{"id": "map-incentives", "research_query": "urban economic geography"}], log=lambda *_: None)
            got = reddit.load(d)["map-incentives"]
        self.assertIn("1/1 concepts", line)
        self.assertTrue(calls[0][1]["Authorization"].startswith("Basic "))
        self.assertTrue(calls[1][1]["Authorization"].startswith("bearer "))
        self.assertIn("oauth.reddit.com/search", calls[1][0])
        self.assertEqual(got["posts"], 2)
        self.assertTrue(got["more_than_shown"])
        self.assertEqual(got["youtube_shared"][0]["youtube_video"], "abcdefghijk")
        self.assertEqual(len(got["questions"]), 2)  # the request ends with "?" too
        self.assertEqual(len(got["requests"]), 1)
        self.assertNotIn("selftext", json.dumps(got))

    def test_missing_keys_and_rate_limit(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("REDDIT_")}
        with unittest.mock.patch.dict(os.environ, env, clear=True), self.assertRaises(reddit.RedditError):
            reddit.Reddit()

        def limited(url, data=None, headers=None, timeout=20):
            return (200, {}, {"access_token": "t"}) if "access_token" in url else (429, {}, {})
        with self.assertRaises(reddit.RedditError):
            reddit.Reddit("a", "b", transport=limited, pause=0).search("x")

    def test_reddit_file_deleted_after_two_days(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "reddit.json")
            f.write_text("{}", encoding="utf-8")
            old = time.time() - 3 * 86400
            os.utime(f, (old, old))
            r = snapshots.prune(d)
            self.assertFalse(f.exists())
            self.assertEqual(len(r["removed"]), 1)



if __name__ == "__main__":
    unittest.main()

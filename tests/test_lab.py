import unittest, tempfile, json
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from niche_lab.catalog import seed_catalog
from niche_lab.sources import Wikimedia, HackerNews, YouTube, SourceError, safe_google_error
from urllib.error import HTTPError
from io import BytesIO
from niche_lab.rank import score, load_reviews, FIELDS
from niche_lab.__main__ import main
from niche_lab.screen import subject_screen, review_packet
from niche_lab.youtube_batch import run_batch
from niche_lab.concepts import concepts
from niche_lab.independent import Questions, Crossref
from niche_lab.scout import scout, diagnostics, write_scout


class LabTests(unittest.TestCase):
    def test_catalog(self):
        c = seed_catalog()
        self.assertEqual(len(c), 240)
        self.assertEqual(len({n.id for n in c}), 240)
        self.assertTrue(all(len(n.alternatives) == 2 for n in c))

    def test_wiki(self):
        today = date(2026, 12, 11)
        start = today - timedelta(days=58)
        data = [
            {"timestamp": (start + timedelta(days=i)).strftime("%Y%m%d") + "00", "views": 100 if i < 28 else 150}
            for i in range(56)
        ]
        r = Wikimedia(lambda u: {"items": data}).collect("Bridge", today)
        self.assertEqual(r["momentum"], 0.5)
        self.assertEqual(r["days"], [28, 28])

    def test_missing_wiki(self):
        with self.assertRaises(SourceError):
            Wikimedia(lambda u: {"items": []}).collect("x")

    def test_hn(self):
        self.assertEqual(HackerNews(lambda u, p: {"nbHits": 12}).collect("robotics")["recent_stories"], 12)

    def test_no_fake_rank(self):
        self.assertIsNone(score()["opportunity_score"])
        self.assertIsNone(score(dict.fromkeys(FIELDS, 5))["opportunity_score"])

    def test_review(self):
        self.assertEqual(score({**dict.fromkeys(FIELDS, 4), "evidence": "fixture"})["opportunity_score"], 80)

    def test_bad_review(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.csv"
            p.write_text("id,evidence,ai_advantage\na,fixture,9\n")
            with self.assertRaises(ValueError):
                load_reviews(p)

    def test_youtube_budget(self):
        calls = []

        def fake(u, p):
            calls.append(u)
            if u.endswith("/search"):
                return {"items": [{"id": {"videoId": "a"}}, {"id": {"videoId": "a"}}], "nextPageToken": "next"}
            if u.endswith("/videos"):
                return {"items": [{"id": "a", "snippet": {"channelId": "c"}}]}
            return {"items": [{"id": "c", "statistics": {"hiddenSubscriberCount": True}}]}

        r = YouTube("fixture", fake, budget=1).search("bridge", pages=2)
        self.assertEqual(len(r["videos"]), 1)
        self.assertEqual(r["search_pages_used"], 1)
        self.assertTrue(r["budget_exhausted"])
        self.assertEqual(len(calls), 3)

    def test_sanitized_google_error(self):
        e = HTTPError(
            "https://example.test",
            400,
            "bad request",
            None,
            BytesIO(b'{"error":{"message":"SECRET","details":[{"reason":"API_KEY_INVALID"},{"reason":"SECRET"}]}}'),
        )
        self.assertEqual(safe_google_error(e), "HTTP 400 (API_KEY_INVALID)")

    def test_youtube_batch(self):
        class Fake:
            used = 0
            budget = 2

            def search(self, q, days, pages, order):
                self.used += 1
                return {
                    "search_pages_used": 1,
                    "videos": [{"id": "fixture"}],
                    "channels": {"c": {}},
                    "more_results": True,
                }

        r = run_batch(Fake(), ["Bridges", "Game theory"])
        self.assertEqual(r["planned"], 4)
        self.assertEqual(r["successful_queries"], 2)
        self.assertEqual(r["results"][2]["status"], "not attempted: budget")
        self.assertEqual(r["results"][1]["order"], "relevance")

    def test_youtube_auth_stop(self):
        class Fake:
            used = 0
            budget = 8

            def search(self, *args, **kwargs):
                self.used += 1
                raise SourceError("HTTP 403")

        r = run_batch(Fake(), ["Bridges", "Game theory"])
        self.assertEqual(r["search_pages_attempted"], 1)
        self.assertEqual(r["successful_queries"], 0)

    def test_concepts(self):
        c = concepts()
        self.assertEqual(len(c), 24)
        self.assertEqual(len({x["id"] for x in c}), 24)
        self.assertTrue(all(x["query_a"] != x["query_b"] for x in c))

    def test_independent_sources(self):
        q = Questions(
            lambda u, p: {
                "items": [{"title": "test", "link": "https://example.test", "content_license": "CC BY-SA 4.0"}],
                "quota_remaining": 99,
            }
        ).collect("physics", "test")
        self.assertEqual(q["questions"][0]["title"], "test")
        c = Crossref(lambda u, p: {"message": {"items": [{"DOI": "10.0/example", "title": ["test"]}]}}).collect("test")
        self.assertEqual(c["works"][0]["DOI"], "10.0/example")

    def test_scout(self):
        class Fake:
            used = 0
            budget = 2

            def search(self, *a, **kw):
                self.used += 1
                return {
                    "as_of": "2026-12-11",
                    "more_results": True,
                    "videos": [
                        {
                            "id": "fixture",
                            "snippet": {"title": "<script>", "channelId": "c"},
                            "statistics": {"viewCount": "5"},
                        }
                    ]
                    * 15,
                    "channels": {"c": {"statistics": {"subscriberCount": "3"}}},
                }

        r = scout(Fake(), limit=2, extra=0)
        self.assertEqual(diagnostics(r)["successful_queries"], 2)
        self.assertEqual(len(r["concepts"][0]["youtube"][0]["videos"]), 12)
        self.assertEqual(r["concepts"][1]["youtube"][0]["status"], "not attempted")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "scout.html"
            write_scout(r, p)
            self.assertNotIn("<script>", p.read_text())

    def test_subject_screen_unknown(self):
        r = subject_screen(
            {
                "a": {"wikimedia": {"recent_daily": 0}},
                "b": {},
                "c": {"wikimedia": {"recent_daily": 12, "momentum": 0.3}},
            }
        )
        self.assertEqual([x["subject"] for x in r], ["c", "a", "b"])
        self.assertIsNone(r[2]["recent_daily"])
        self.assertEqual(r[1]["recent_daily"], 0)

    def test_generation(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "catalog.json"
            self.assertEqual(main(["generate", "--out", str(p)]), 0)
            self.assertEqual(len(json.loads(p.read_text())), 240)

    def test_research(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("niche_lab.__main__.Wikimedia.collect", return_value={"recent_daily": 100}),
        ):
            self.assertEqual(main(["research", "--subjects", "1", "--out", d]), 0)
            r = json.loads((Path(d) / "report.json").read_text())
            self.assertEqual(len(r["niches"]), 6)
            self.assertTrue(all(x["opportunity_score"] is None for x in r["niches"]))
            packet = json.loads((Path(d) / "review-packet.json").read_text())
            self.assertEqual(len(packet["hypotheses"]), 6)
            self.assertIn("audience_demand", packet["rubric"])

    def test_failed_source(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("niche_lab.__main__.Wikimedia.collect", side_effect=SourceError("fixture")),
        ):
            self.assertEqual(main(["research", "--subjects", "1", "--out", d]), 2)
            r = json.loads((Path(d) / "report.json").read_text())
            self.assertEqual(r["coverage"]["wikimedia"]["successful"], 0)
            self.assertTrue(r["errors"])


if __name__ == "__main__":
    unittest.main()

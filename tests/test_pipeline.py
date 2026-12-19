"""Concept hypotheses, small-channel sampling, collected evidence, watch sheet, doctor and calibration."""

import csv
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from unittest.mock import patch

from niche_lab import calibrate as cal
from niche_lab import claude_review
from niche_lab.__main__ import main
from niche_lab.catalog import concept_catalog, full_catalog
from niche_lab.concepts import concepts
from niche_lab.doctor import check, render
from niche_lab.evidence import evidence_urls, load_collected, summarize
from niche_lab.rank import FIELDS
from niche_lab.scout import pick_sample, scout
from niche_lab.watch import CSV_FIELDS, Handler, Server, shortlist, write_sheet

CONCEPT = concepts()[0]["id"]  # evolution-games
SMALL, BIG = "UC" + "s" * 22, "UC" + "b" * 22


def vid(i):
    return f"video{i:06d}"[:11]


def fake_video(i, channel):
    return {
        "id": vid(i),
        "snippet": {"title": f"Video {i}", "channelId": channel, "channelTitle": channel[:4], "publishedAt": "2026-11-01T00:00:00Z"},
        "statistics": {"viewCount": str(1000 * i)},
        "contentDetails": {"duration": "PT5M"},
    }


CHANNELS = {
    SMALL: {"statistics": {"subscriberCount": "800"}},
    BIG: {"statistics": {"subscriberCount": "2000000"}},
}


class FakeYouTube:
    used = 0
    budget = 2

    def search(self, *a, **kw):
        self.used += 1
        # 20 results: 16 big-channel videos first, then 4 small-channel ones (as relevance order tends to do).
        videos = [fake_video(i, BIG) for i in range(16)] + [fake_video(i, SMALL) for i in range(16, 20)]
        return {"as_of": "2026-12-19", "more_results": True, "videos": videos, "channels": CHANNELS}


def write_scout_fixture(folder):
    report = scout(FakeYouTube(), limit=1, extra=0)
    Path(folder, "scout.json").write_text(json.dumps(report), encoding="utf-8")
    return report


class ConceptCatalogTests(unittest.TestCase):
    def test_concepts_are_hypotheses(self):
        ideas = concept_catalog()
        self.assertEqual(len(ideas), 24)
        self.assertTrue(all(n.id == "concept-" + n.concept and n.format == "concept" for n in ideas))
        self.assertEqual(len({n.id for n in full_catalog()}), 264)

    def test_research_concepts_only(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["research", "--subjects", "0", "--concept", CONCEPT, "--out", d]), 0)
            packet = json.loads(Path(d, "review-packet.json").read_text(encoding="utf-8"))
        self.assertEqual([h["id"] for h in packet["hypotheses"]], ["concept-" + CONCEPT])

    def test_research_needs_a_selection(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["research", "--subjects", "0"])
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["research", "--concept", "no-such-concept"])


class SampleTests(unittest.TestCase):
    def test_small_channels_get_reserved_slots(self):
        videos = [fake_video(i, BIG) for i in range(16)] + [fake_video(i, SMALL) for i in range(16, 20)]
        picked, info = pick_sample(videos, CHANNELS)
        self.assertEqual(len(picked), 12)
        self.assertEqual(info["small_channel_kept"], 4)  # all 4 available, though they ranked last
        self.assertEqual(info["returned"], 20)
        ids = [v["id"] for v in picked]
        self.assertEqual(ids, sorted(ids))  # API order preserved

    def test_hidden_subscribers_are_not_small(self):
        hidden = {BIG: {"statistics": {"hiddenSubscriberCount": True}}}
        _, info = pick_sample([fake_video(1, BIG)], hidden)
        self.assertEqual(info["small_channel_kept"], 0)

    def test_scout_records_sample(self):
        r = scout(FakeYouTube(), limit=1, extra=0)
        q = r["concepts"][0]["youtube"][0]
        self.assertEqual(q["sample"]["small_channel_kept"], 4)
        self.assertEqual(len(q["videos"]), 12)


class EvidenceTests(unittest.TestCase):
    def fixture(self, d):
        write_scout_fixture(d)
        small_video = vid(16)
        Path(d, "history.json").write_text(
            json.dumps(
                {
                    "as_of": "2026-12-19",
                    "channels": [{"id": SMALL, "snippet": {"title": "Small"}, "statistics": {"subscriberCount": "800"},
                                  "sample_upload_ids": [small_video]}],
                    "videos": [fake_video(16, SMALL)],
                }
            ),
            encoding="utf-8",
        )
        Path(d, f"comments-{small_video}.json").write_text(
            json.dumps({"video": small_video, "order": "relevance", "comments": [{"textOriginal": "Great sim!", "likeCount": 4}]}),
            encoding="utf-8",
        )
        Path(d, "transcripts").mkdir()
        Path(d, "transcripts", small_video + ".json").write_text(
            json.dumps({"segments": [{"text": "Today we simulate", "start": 0, "duration": 2}]}), encoding="utf-8"
        )
        with Path(d, "watch-notes.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            w.writeheader()
            w.writerow({"concept_id": CONCEPT, "video_id": small_video, "video_url": "https://www.youtube.com/watch?v=" + small_video,
                        "visuals": "Stock footage with AI voice", "quality": "2"})
        return small_video

    def test_bundle_links_everything_to_the_concept(self):
        with tempfile.TemporaryDirectory() as d:
            small_video = self.fixture(d)
            b = load_collected(d)[CONCEPT]
        self.assertEqual(len(b["videos"]), 12)
        self.assertEqual(b["channel_histories"][0]["recent_uploads"][0]["views"], 16000)
        self.assertEqual(b["comments"][0]["sample"][0]["text"], "Great sim!")
        self.assertIn("Today we simulate", b["transcript_excerpts"][0]["opening"])
        self.assertEqual(b["watch_notes"][0]["visuals"], "Stock footage with AI voice")
        self.assertIn("https://www.youtube.com/watch?v=" + small_video, evidence_urls(b))
        self.assertIn("1 watch notes", summarize(b))

    def test_no_scout_is_an_error(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            load_collected(d)

    def test_research_attaches_evidence_and_review_can_cite_it(self):
        with tempfile.TemporaryDirectory() as d:
            small_video = self.fixture(d)
            out = Path(d, "out")
            with redirect_stdout(io.StringIO()):
                code = main(["research", "--subjects", "0", "--concept", CONCEPT, "--collected", d, "--out", str(out)])
            self.assertEqual(code, 0)
            packet = json.loads((out / "review-packet.json").read_text(encoding="utf-8"))
            h = packet["hypotheses"][0]
            self.assertIn("collected", h)
            self.assertIn("Collected:", (out / "report.html").read_text(encoding="utf-8"))

            prompt = claude_review.build_prompt(h, {})
            self.assertIn("<collected_evidence>", prompt)
            self.assertNotIn('"collected"', prompt.split("</hypothesis>")[0])

            url = "https://www.youtube.com/watch?v=" + small_video
            dims = {f: {"score": 3, "reasoning": "r", "sources": [url]} for f in FIELDS}
            submit = {"type": "tool_use", "name": "submit_review",
                      "input": {"dimensions": dims, "summary": "s", "uncertainties": "", "pilot_ideas": []}}
            from tests.test_improvements import FakeClient, response

            result = claude_review.review_one(FakeClient([response([submit], stop="tool_use")]), h, {})
            self.assertEqual(result["dimensions"]["quality_gap"]["score"], 3)  # lab URL counts as seen


class WatchTests(unittest.TestCase):
    def test_shortlist_puts_small_channels_first(self):
        with tempfile.TemporaryDirectory() as d:
            report = write_scout_fixture(d)
        groups = shortlist([report], per_concept=4)
        smalls = [v["small"] for v in groups[0]["videos"]]
        self.assertEqual(smalls, [True, False, True, False])

    def test_sheet_escapes_titles(self):
        report = scout(FakeYouTube(), limit=1, extra=0)
        report["concepts"][0]["youtube"][0]["videos"][0]["snippet"]["title"] = "<script>alert(1)</script>"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "watch.html")
            write_sheet(shortlist([report], 12), p)
            text = p.read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", text)
        self.assertIn("youtube-nocookie.com/embed", text)

    def test_save_endpoint(self):
        with tempfile.TemporaryDirectory() as d:
            server = Server(("127.0.0.1", 0), partial(Handler, directory=d))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            port = server.server_address[1]
            body = (",".join(CSV_FIELDS) + "\r\n" + CONCEPT + ",x\r\n").encode()

            def post(headers):
                req = urllib.request.Request(f"http://127.0.0.1:{port}/save-notes", data=body, headers=headers, method="POST")
                try:
                    with urllib.request.urlopen(req, timeout=5) as r:
                        return r.status
                except urllib.error.HTTPError as e:
                    return e.code

            try:
                self.assertEqual(post({"Origin": "https://evil.example"}), 403)
                self.assertEqual(post({"Host": "evil.example", "Origin": "http://evil.example"}), 403)
                self.assertFalse(Path(d, "watch-notes.csv").exists())
                self.assertEqual(post({"Origin": f"http://127.0.0.1:{port}"}), 204)
                self.assertTrue(Path(d, "watch-notes.csv").read_text(encoding="utf-8").startswith("concept_id,"))
            finally:
                server.shutdown()
                server.server_close()


class DoctorTests(unittest.TestCase):
    def test_init_and_live(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"YOUTUBE_API_KEY": "fixture"}):
            Path(d, ".env.example").write_text("YOUTUBE_API_KEY=\n", encoding="utf-8")
            result = check(Path(d, ".env"), Path(d, ".env.example"), init=True, live=True,
                           ephemeral=Path(d, "none"), transport=lambda u, p: {"items": [{"id": "x"}]})
            self.assertTrue(Path(d, ".env").is_file())
        text = render(result)
        self.assertIn("[OK] YouTube key works", text)
        self.assertNotIn("fixture", text)  # never prints key values


class CalibrateTests(unittest.TestCase):
    def test_calibration(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "table.csv").write_text(
                "Content,Video title,Views,Average view duration,Impressions,Impressions click-through rate (%)\n"
                "Total,,600,,,\n"
                "aaaaaaaaaaa,A,100,0:01:00,1000,2.5\n"
                "bbbbbbbbbbb,B,200,0:02:00,1000,3.5\n"
                "ccccccccccc,C,300,0:03:00,1000,4.5\n",
                encoding="utf-8",
            )
            Path(d, "pilots.csv").write_text(
                "video_id,hypothesis_id\naaaaaaaaaaa,h1\nbbbbbbbbbbb,h2\nccccccccccc,h3\n", encoding="utf-8"
            )
            rows = [f"h{i}," + ",".join([str(i)] * len(FIELDS)) + ",fixture" for i in (1, 2, 3)]
            Path(d, "reviews.csv").write_text("id," + ",".join(FIELDS) + ",evidence\n" + "\n".join(rows) + "\n", encoding="utf-8")
            result = cal.calibrate(Path(d, "table.csv"), Path(d, "pilots.csv"), Path(d, "reviews.csv"))
        corr = result["rank_correlation"]["opportunity_score"]
        self.assertEqual(corr["views"], {"spearman": 1.0, "n": 3})
        self.assertEqual(corr["avg_view_seconds"]["spearman"], 1.0)
        self.assertIn("ctr_percent", corr)
        self.assertIn("impressions", corr)
        self.assertEqual(result["missing_analytics"], [])

    def test_too_few_pairs(self):
        self.assertEqual(cal.spearman([1, 2], [3, 4]), (None, 2))
        self.assertEqual(cal.spearman([1, None, 2, 3], [1, 5, 2, 3])[1], 3)


if __name__ == "__main__":
    unittest.main()

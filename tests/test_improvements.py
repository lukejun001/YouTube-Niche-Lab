import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from niche_lab import claude_review
from niche_lab.collect import main as collect_main
from niche_lab.env import load_env
from niche_lab.html_report import write_report
from niche_lab.rank import FIELDS, load_reviews, score
from niche_lab.__main__ import main


def response(content, stop="end_turn", searches=0):
    usage = SimpleNamespace(input_tokens=100, output_tokens=50, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=searches))
    return SimpleNamespace(content=content, stop_reason=stop, usage=usage, model="claude-opus-5-5",
                           container=SimpleNamespace(id="cont_1"))


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def submission(**overrides):
    dims = {f: {"score": 4, "reasoning": f"{f} reasoning", "sources": []} for f in FIELDS}
    dims.update(overrides)
    return {"dimensions": dims, "summary": "Looks promising.", "uncertainties": "Small sample.", "pilot_ideas": ["idea"]}


def packet(tmp):
    data = {"hypotheses": [{"id": "bridges-simulation", "subject": "Bridges", "format": "simulation", "advantage": "a", "pilot": "p", "links": {}},
                           {"id": "bridges-data-story", "subject": "Bridges", "format": "data-story", "advantage": "a", "pilot": "p", "links": {}}],
            "subjects": [{"subject": "Bridges", "recent_daily": 300}]}
    path = Path(tmp) / "packet.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class EnvTests(unittest.TestCase):
    def test_load_env(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"NL_SET": "shell"}, clear=False):
            p = Path(d) / ".env"
            p.write_text('# comment\nNL_A=1\nexport NL_B="two words"\nNL_C=x # note\nNL_SET=file\nbad line\nNL_EMPTY=\n', encoding="utf-8")
            loaded = load_env(p)
            self.assertEqual(os.environ["NL_A"], "1")
            self.assertEqual(os.environ["NL_B"], "two words")
            self.assertEqual(os.environ["NL_C"], "x")
            self.assertEqual(os.environ["NL_SET"], "shell")  # shell wins
            self.assertNotIn("NL_EMPTY", os.environ)
            self.assertEqual(sorted(loaded), ["NL_A", "NL_B", "NL_C"])
            for k in loaded:
                del os.environ[k]

    def test_missing_env_file(self):
        self.assertEqual(load_env(Path(tempfile.gettempdir()) / "definitely-missing.env"), [])


class RankTests(unittest.TestCase):
    def test_partial_review(self):
        r = score({"evidence": "x", "ai_advantage": 4, "quality_gap": 3})
        self.assertIsNone(r["opportunity_score"])
        self.assertEqual(r["dimensions_reviewed"], 2)
        self.assertIn("partial", r["status"])

    def test_scores_without_evidence_are_ignored(self):
        self.assertEqual(score(dict.fromkeys(FIELDS, 5))["dimensions_reviewed"], 0)


class ClaudeReviewTests(unittest.TestCase):
    def test_review_flow_and_guards(self):
        seen = "https://example.com/real-video"
        first = response([{"type": "server_tool_use", "name": "web_search"},
                          {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": seen}]}],
                         stop="pause_turn", searches=1)
        submitted = submission(
            quality_gap={"score": 4, "reasoning": "cited", "sources": [seen + "/"]},
            audience_demand={"score": 3, "reasoning": "made up", "sources": ["https://fabricated.example"]},
            entry_ease={"score": 7, "reasoning": "out of range", "sources": [seen]},
        )
        second = response([{"type": "tool_use", "name": "submit_review", "input": submitted}], stop="tool_use")
        client = FakeClient([first, second])
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "reviews.csv"
            summary = claude_review.run(packet(d), out, limit=1, client=client, log=lambda *_: None)
            self.assertEqual(summary["reviewed"], 1)
            self.assertEqual(summary["usage"]["web_searches"], 1)
            self.assertEqual(len(client.calls), 2)
            self.assertEqual(client.calls[1]["container"], "cont_1")
            self.assertEqual(client.calls[0]["fallbacks"], "default")
            self.assertEqual(client.calls[0]["model"], "claude-opus-5-5")
            rows = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(rows[0]["quality_gap"], "4")
            self.assertEqual(rows[0]["audience_demand"], "")  # fabricated source -> score removed
            self.assertEqual(rows[0]["entry_ease"], "")  # out of range
            self.assertIn("AI draft", rows[0]["evidence"])
            self.assertIn("https://fabricated.example", (Path(d) / "reviews.json").read_text(encoding="utf-8"))
            # Round-trips into the research command's review loader.
            reviews = load_reviews(out)
            # 8 dimensions minus 3 removed: audience_demand (fabricated source), entry_ease (out of range),
            # policy_safety (needs a source, had none).
            self.assertEqual(score(reviews["bridges-simulation"])["dimensions_reviewed"], 5)

    def test_refusal_and_merge(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "reviews.csv"
            out.write_text("id," + ",".join(FIELDS) + ",evidence\nbridges-data-story," + ",".join(["1"] * len(FIELDS))
                           + ",kept\n", encoding="utf-8")
            client = FakeClient([response([], stop="refusal")])
            summary = claude_review.run(packet(d), out, ids=["bridges-simulation"], client=client, log=lambda *_: None)
            self.assertEqual(summary["reviewed"], 0)
            rows = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
            self.assertEqual([r["id"] for r in rows], ["bridges-data-story"])

    def test_nudges_when_no_submission(self):
        done = response([{"type": "tool_use", "name": "submit_review", "input": submission()}], stop="tool_use")
        client = FakeClient([response([{"type": "text", "text": "thinking aloud"}]), done])
        result = claude_review.review_one(client, {"id": "x"}, {})
        self.assertNotIn("error", result)
        self.assertEqual(client.calls[1]["messages"][-1]["role"], "user")

    def test_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                claude_review.run(packet(d), Path(d) / "o.csv", ids=["nope"], client=FakeClient([]))
            with self.assertRaises(ValueError):
                claude_review.run(packet(d), Path(d) / "o.csv", limit=99, client=FakeClient([]))


class ReportTests(unittest.TestCase):
    def test_report_escapes_and_has_controls(self):
        niche = {"id": "x", "subject": "<b>S</b>", "format": "f", "status": "partial review (1/6 dimensions)",
                 "opportunity_score": None, "dimensions_reviewed": 1, "dimension_scores": {"ai_advantage": 4.0},
                 "review_evidence": "<img src=x onerror=alert(1)>", "advantage": "a", "pilot": "p",
                 "links": {"YouTube": "https://www.youtube.com/results?search_query=a&b"}}
        report = {"as_of": "now", "coverage": {}, "errors": {}, "niches": [niche],
                  "subject_screen": [{"subject": "<b>S</b>", "recent_daily": None, "prior_daily": None, "momentum": None,
                                      "hn_recent_stories": None, "wiki_url": None, "status": "unknown"}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.html"
            write_report(report, p)
            text = p.read_text(encoding="utf-8")
        self.assertNotIn("<img src=x", text)
        self.assertNotIn("<b>S</b>", text)
        self.assertIn('id="freviewed"', text)
        self.assertIn("search_query=a&amp;b", text)


class CliTests(unittest.TestCase):
    def test_review_without_packet(self):
        with tempfile.TemporaryDirectory() as d, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["review", "--packet", str(Path(d) / "missing.json")]), 2)
        self.assertIn("research", err.getvalue())

    def test_youtube_without_key(self):
        with patch.dict(os.environ, {"YOUTUBE_API_KEY": "", "YOUTUBE_KEY": ""}), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["youtube", "bridges"]), 2)
        self.assertIn(".env", err.getvalue())

    def test_subjects_command(self):
        with patch("builtins.print") as fake:
            self.assertEqual(main(["subjects"]), 0)
        self.assertIn("Bridges", fake.call_args[0][0])

    def test_collect_errors_return_code(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(collect_main(["comments", "not-a-video-id"]), 2)
            self.assertEqual(collect_main(["frames", "missing-file.mp4"]), 2)


if __name__ == "__main__":
    unittest.main()

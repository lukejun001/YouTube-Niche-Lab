"""Unattended pipeline, chat reviews and the chatbot connector."""

import asyncio
import csv
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")  # count only the curated concepts

from niche_lab import chat_review, pipeline


def run_quiet(tmp, **kw):
    env = {k: v for k, v in os.environ.items() if k not in ("YOUTUBE_API_KEY", "YOUTUBE_KEY")}
    pipeline.save_config({"clickstream": False, "signals": False}, Path(tmp, "state"))  # tests never download
    with patch.dict(os.environ, env, clear=True), patch("niche_lab.env.load_env", lambda *a, **k: None), \
            patch("niche_lab.gates.GOAL_FILE", Path(tmp, "goal.json")), \
            patch("niche_lab.chat_review.LOG", Path(tmp, "log.jsonl")), patch("niche_lab.gates.PILOTS", Path(tmp, "pilots")):
        return pipeline.run(state=Path(tmp, "state"), ephemeral=Path(tmp, "eph"), output=Path(tmp, "out"), **kw)


class PipelineTests(unittest.TestCase):
    def test_run_skips_what_cannot_run_and_still_reports(self):
        with tempfile.TemporaryDirectory() as d:
            st = run_quiet(d)
            saved = json.loads(Path(d, "state", "status.json").read_text(encoding="utf-8"))
            lock_left = Path(d, "state", "lock.json").exists()
            report = json.loads(Path(d, "out", "report.json").read_text(encoding="utf-8"))
        states = {k: v["state"] for k, v in st["stages"].items()}
        self.assertEqual(states, {"check": "done", "prune": "done", "scout": "skipped", "collect": "skipped",
                                  "discover": "done", "markets": "skipped", "signals": "skipped", "reddit": "skipped", "performance": "done",
                                  "analyze": "skipped", "report": "done", "ideas": "done", "tasks": "done"})
        self.assertIn("YOUTUBE_API_KEY", st["stages"]["scout"]["detail"])
        self.assertEqual(saved["stages"], st["stages"])
        self.assertIsNotNone(saved["run_finished"])
        self.assertFalse(lock_left)
        self.assertEqual(len(report["niches"]), 24)

    def test_settings_are_validated(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = pipeline.save_config({"max_videos": 3, "concepts": ["city-lab"]}, d)
            self.assertEqual(pipeline.load_config(d)["max_videos"], 3)
            self.assertEqual(cfg["per_concept"], 2)
            for bad in ({"max_videos": 500}, {"rights_basis": " "}, {"nope": 1}):
                with self.assertRaises(ValueError):
                    pipeline.save_config(bad, d)

    def test_stale_lock_is_ignored_and_live_lock_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "lock.json").write_text(json.dumps({"pid": 999999}), encoding="utf-8")
            self.assertIsNone(pipeline.running(d))
            Path(d, "lock.json").write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
            self.assertIsNotNone(pipeline.running(d))
            with self.assertRaises(RuntimeError):
                pipeline.run(state=d)


class ChatReviewTests(unittest.TestCase):
    def test_review_prompt_and_save(self):
        with tempfile.TemporaryDirectory() as d:
            run_quiet(d, stages=("report",))
            packet, out = Path(d, "out", "review-packet.json"), Path(d, "out", "reviews.csv")
            text = chat_review.prompt("concept-city-lab", packet)
            self.assertIn("save_niche_review", text)
            self.assertNotIn("call submit_review", text)
            dims = {
                "quality_gap": {"score": 4, "reasoning": "few explainers", "sources": ["https://example.org/a"]},
                "entry_ease": {"score": 3, "reasoning": "no source given", "sources": []},
                "audience_demand": {"score": 9, "reasoning": "out of range", "sources": ["https://example.org/b"]},
            }
            scores = chat_review.save("concept-city-lab", dims, "Promising", "Small sample", ["Pilot A"],
                                      "Claude in a test", packet, out, log_path=Path(d, "log.jsonl"))
            with out.open(encoding="utf-8") as f:
                row = next(csv.DictReader(f))
            with self.assertRaises(ValueError):
                chat_review.save("nope", dims, "x", packet_path=packet, out_csv=out, log_path=Path(d, "log.jsonl"))
        self.assertEqual(scores["quality_gap"], 4)
        self.assertIsNone(scores["entry_ease"])  # evidence-required dimension without a source
        self.assertIsNone(scores["audience_demand"])  # outside 0-5
        self.assertEqual(row["id"], "concept-city-lab")
        self.assertIn("Claude in a test", row["evidence"])
        self.assertIn("not machine-checked", row["evidence"])
        self.assertIn("Pilot A", row["evidence"])


@unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP SDK not installed")
class ConnectorTests(unittest.TestCase):
    def test_tools_are_registered_with_schemas(self):
        cwd = os.getcwd()
        try:
            from niche_lab import mcp_server

            tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
        finally:
            os.chdir(cwd)
        self.assertGreaterEqual(set(tools), {
            "lab_status", "start_pipeline", "pipeline_progress", "next_task", "submit_task",
            "niche_report", "niche_detail", "schedule_pipeline", "open_keys_file", "set_goal", "record_prediction",
            "trends_links", "import_trends",
        })
        self.assertIn("result", tools["submit_task"].input_schema["properties"])
        self.assertIn("next_task", mcp_server.INSTRUCTIONS)


if __name__ == "__main__":
    unittest.main()

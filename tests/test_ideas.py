"""The chat work queue and idea dossiers, end to end on fixture evidence."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("NICHE_LAB_EXTRAS", "0")

from niche_lab import ideas, tasks  # noqa: E402
from niche_lab.rank import FIELDS  # noqa: E402
from tests.test_stages import CID, iso, write_snapshots  # noqa: E402

HID = "concept-" + CID


def make_lab(d):
    lab = tasks.Lab(Path(d, "eph"), Path(d, "out"), Path(d, "state"))
    write_snapshots(lab.ephemeral)
    lab.output.mkdir(parents=True)
    lab.packet.write_text(json.dumps({"rules": ["Use real evidence."], "scale": "0-5", "subjects": [], "hypotheses": [
        {"id": HID, "subject": "game theory", "format": "concept", "advantage": "a", "pilot": "p", "links": {}}]}),
        encoding="utf-8")
    # one competitor video analyzed, its stills waiting for a chat
    vid = "aaaaaaaaaaa"
    folder = lab.analysis / "pending-frames" / vid
    folder.mkdir(parents=True)
    (folder / "frame-01.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    (folder / "manifest.json").write_text(json.dumps({"video": vid, "url": "https://www.youtube.com/watch?v=" + vid,
                                                      "frames": [{"file": "frame-01.jpg", "timestamp_seconds": 3}],
                                                      "context": {"concept_id": CID}, "guidance": "g"}), encoding="utf-8")
    (lab.analysis / f"{vid}.json").write_text(json.dumps({
        "video": vid, "url": "https://www.youtube.com/watch?v=" + vid, "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "context": {"concept_id": CID, "title": "Fixture video", "small_channel": True},
        "measurements": {"duration_seconds": 600, "cuts_per_minute": 12.0}, "chat_frames": {"count": 1}}), encoding="utf-8")
    lab.rebuild()
    return lab


NOTES = {"hook": "h", "visuals": "v", "audio": "a", "structure": "s", "weakness": "Slow, static diagrams",
         "footage_types": ["2D animation"], "effort": "medium", "quality": 2, "confidence": "medium", "reviewer": "test"}
DIMS = {f: {"score": 4, "reasoning": "r", "sources": ["https://example.org/x"]} for f in FIELDS}
BRIEF = {f: f"{f} text" for f in ideas.TEXT_FIELDS} | {"episodes": [f"Episode {i}" for i in range(1, 11)], "reviewer": "test"}


class QueueTests(unittest.TestCase):
    def test_queue_takes_one_niche_from_evidence_to_a_written_plan(self):
        with tempfile.TemporaryDirectory() as d:
            lab = make_lab(d)
            ids = [t for t, _ in tasks.queue(lab)]
            self.assertEqual(ids[0], "describe_video:aaaaaaaaaaa")  # most valuable first
            text, images = tasks.describe(lab, ids[0])
            self.assertEqual(len(images), 1)
            tasks.submit(lab, ids[0], NOTES)
            self.assertFalse((lab.analysis / "pending-frames" / "aaaaaaaaaaa").exists())

            ids = [t for t, _ in tasks.queue(lab)]
            self.assertIn(f"check_breakouts:{HID}", ids)
            text, _ = tasks.describe(lab, f"check_breakouts:{HID}")
            self.assertIn("bbbbbbbbbbb", text)
            tasks.submit(lab, f"check_breakouts:{HID}", {"relevant": ["aaaaaaaaaaa", "bbbbbbbbbbb"]})

            ids = [t for t, _ in tasks.queue(lab)]
            self.assertIn(f"review:advocate:{HID}", ids)
            self.assertIn(f"review:sceptic:{HID}", ids)
            self.assertIn("SCEPTIC", tasks.describe(lab, f"review:sceptic:{HID}")[0])
            self.assertIn("competitor_study", tasks.describe(lab, f"review:advocate:{HID}")[0])
            for role in ("advocate", "sceptic"):
                tasks.submit(lab, f"review:{role}:{HID}", {"dimensions": DIMS, "summary": f"{role} view", "reviewer": "test"})

            ids = [t for t, _ in tasks.queue(lab)]
            self.assertIn(f"write_brief:{HID}", ids)
            with self.assertRaises(ValueError):
                tasks.submit(lab, f"write_brief:{HID}", BRIEF | {"episodes": ["only one"]})
            tasks.submit(lab, f"write_brief:{HID}", BRIEF)
            self.assertNotIn(f"write_brief:{HID}", [t for t, _ in tasks.queue(lab)])

            dossier = (lab.output / "ideas" / f"{CID}.md").read_text(encoding="utf-8")
            index = (lab.output / "ideas" / "README.md").read_text(encoding="utf-8")
        self.assertIn("**Pitch.** pitch text", dossier)
        self.assertIn("10. Episode 10", dossier)
        self.assertIn("Slow, static diagrams", dossier)  # competitor weakness from the chat's notes
        self.assertIn("2 confirmed on-topic newcomer channels", dossier)
        self.assertIn("| yes |", index)

    def test_candidates_are_promoted_or_declined_once(self):
        with tempfile.TemporaryDirectory() as d:
            lab = make_lab(d)
            hits = [{"video": f"v{i}", "title": "t", "views": 50000, "why": "small channel"} for i in range(2)]
            (lab.ephemeral / "discovery.json").write_text(json.dumps({"probes": [
                {"topic": "Traffic waves", "as_of": iso(0), "newcomer_breakouts": hits},
                {"topic": "Lonely topic", "as_of": iso(0), "newcomer_breakouts": hits[:1]}]}), encoding="utf-8")
            ids = [t for t, _ in tasks.queue(lab)]
            self.assertIn("consider_candidate:Traffic waves", ids)
            self.assertNotIn("consider_candidate:Lonely topic", ids)  # one breakout is not a pattern
            tasks.submit(lab, "consider_candidate:Traffic waves", {"promote": False, "reason": "too broad"})
            decided = json.loads(lab.decisions.read_text(encoding="utf-8"))
            self.assertNotIn("consider_candidate:Traffic waves", [t for t, _ in tasks.queue(lab)])
        self.assertTrue(decided["Traffic waves"].startswith("declined"))

    def test_unknown_task_and_bad_result(self):
        with tempfile.TemporaryDirectory() as d:
            lab = make_lab(d)
            with self.assertRaises(ValueError):
                tasks.submit(lab, "dance:now", {})
            with self.assertRaises(ValueError):
                tasks.submit(lab, f"write_brief:{HID}", "not an object")


if __name__ == "__main__":
    unittest.main()

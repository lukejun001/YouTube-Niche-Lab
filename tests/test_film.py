"""Offline checks for the film edit. No media files, rendering libraries or network required."""
import unittest

from films.ice_king.master import markers
from films.ice_king.subtitles import HERE, captions


class FilmTests(unittest.TestCase):
    def test_chapters_are_contiguous(self):
        job = {
            "episode": {"scenes": [{"chapter": "Ship #1"}, {"chapter": "Winter"}]},
            "timeline": [{"start": 0}, {"start": 39.161}],
            "total": 62.207,
        }
        result = markers(job)
        self.assertIn("START=0\nEND=39161\ntitle=Ship \\#1", result)
        self.assertIn("START=39161\nEND=62207\ntitle=Winter", result)
        job["timeline"][1]["start"] = 0
        with self.assertRaises(ValueError):
            markers(job)

    def test_caption_breaks_and_timing(self):
        lines = (HERE / "captions.txt").read_text(encoding="utf-8-sig").splitlines()
        self.assertTrue(all(line.count("|") <= 1 for line in lines))
        text = " ".join(lines).replace("|", " ")
        words = [
            {"w": word, "start": i * .25, "end": i * .25 + .19}
            for i, word in enumerate(text.split())
        ]
        ep = {"scenes": [{"_words": words}]}
        timeline = [{"start": 1.25, "dur": 120}]
        result = captions(ep, timeline)
        self.assertIn("00:00:01,250 --> 00:00:03,250", result)
        self.assertIn("of a quarter of a million dollars,", result)
        self.assertEqual(len(result.strip().split("\n\n")), len(lines))
        words[0]["w"] = "Mismatch"
        with self.assertRaises(ValueError):
            captions(ep, timeline)

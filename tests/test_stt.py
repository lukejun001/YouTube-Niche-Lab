import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from niche_lab import stt

VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.500 align:start position:0%
today<00:00:00.500><c> we</c><c> build</c>

00:00:02.500 --> 00:00:02.510
today we build

00:00:02.510 --> 00:00:05.000
today we build
a city simulation &amp; more
"""


class Fake:
    def __init__(self, files=None, err="", code=0):
        self.files, self.err, self.code, self.cmds = files or {}, err, code, []

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        folder = Path(cmd[cmd.index("-o") + 1]).parent
        for name, text in self.files.items():
            (folder / name).write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, self.code, "", self.err)


class SttTests(unittest.TestCase):
    def test_parse_vtt_drops_rollup_repeats_and_tags(self):
        cues = stt.parse_vtt(VTT)
        self.assertEqual([c[2] for c in cues], ["today we build", "a city simulation & more"])

    def test_captions_prefer_uploaded_and_skip_media(self):
        fake = Fake({"captions.en-orig.vtt": VTT.replace("city", "town"), "captions.en.vtt": VTT})
        with tempfile.TemporaryDirectory() as d:
            r = stt.fetch_captions("https://www.youtube.com/watch?v=aqz-KE-bpKQ", d, fake)
        self.assertIn("--skip-download", fake.cmds[0])
        self.assertNotIn("--cookies", fake.cmds[0])
        self.assertIn("city", r["opening"])
        self.assertEqual(r["words"], 8)

    def test_caption_rate_limit_stops(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(stt.RouteBlocked):
            stt.fetch_captions("https://www.youtube.com/watch?v=aqz-KE-bpKQ", d, Fake(err="HTTP Error 429", code=1))

    def test_caption_rate_limit_turns_captions_off_for_the_day(self):
        with tempfile.TemporaryDirectory() as d:
            usage = Path(d, "u.json")
            fake = Fake(err="HTTP Error 429", code=1)
            r = stt.transcribe("aqz-KE-bpKQ", "https://www.youtube.com/watch?v=aqz-KE-bpKQ", None, Path(d, "w"),
                               routes=("captions",), exports=None, runner=fake, usage_path=usage)
            again = stt.transcribe("aqz-KE-bpKQ", "u", None, Path(d, "w2"), routes=("captions",), exports=None,
                                   runner=fake, usage_path=usage)
        self.assertIsNone(r["route"])
        self.assertIn("off for today", r["tried"][0]["skipped"])
        self.assertEqual(len(fake.cmds), 1)  # the second video never asked YouTube
        self.assertIn("earlier today", again["tried"][0]["skipped"])

    def test_router_falls_through_to_hosted_and_counts_allowance(self):
        calls = []

        def transport(url, body, headers):
            calls.append((url, headers))
            return 200, {"language": "en", "segments": [{"start": 0, "end": 6, "text": "hello there friends"}]}
        with tempfile.TemporaryDirectory() as d:
            usage = Path(d, "usage.json")
            mp3 = Path(d, "speech.mp3")
            mp3.write_bytes(b"x" * 100)
            with patch.object(stt, "extract_audio", lambda media, out, kind="wav", max_seconds=None: mp3), \
                    patch.object(stt, "audio_seconds", lambda p: 59.2), \
                    patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}):
                r = stt.transcribe("aqz-KE-bpKQ", "u", Path(d, "media.mp4"), Path(d, "w"),
                                   routes=("exports", "groq"), exports=d, transport=transport, usage_path=usage)
            saved = json.loads(usage.read_text(encoding="utf-8"))
        self.assertEqual(saved["groq"]["seconds"], 60)
        self.assertEqual(r["words"], 3)
        self.assertEqual(r["words_per_spoken_minute"], 30)
        self.assertEqual(r["tried"][0]["route"], "exports")
        self.assertIn("Bearer", calls[0][1]["Authorization"])

    def test_allowance_and_rate_limit_skip_the_route(self):
        with tempfile.TemporaryDirectory() as d:
            usage = Path(d, "u.json")
            stt.reserve("groq", 5900, usage)
            with self.assertRaises(stt.Unavailable):
                stt.reserve("groq", 200, usage)
            stt.block("cloudflare", usage)
            with self.assertRaises(stt.Unavailable):
                stt.reserve("cloudflare", 10, usage)

    def test_no_key_means_skip(self):
        with tempfile.TemporaryDirectory() as d:
            mp3 = Path(d, "a.mp3")
            mp3.write_bytes(b"x")
            with self.assertRaises(stt.Unavailable):
                stt.groq(mp3, 10, key="", usage_path=Path(d, "u.json"))


if __name__ == "__main__":
    unittest.main()

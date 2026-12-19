"""Download -> analyze -> delete. Downloads are faked; measurements use real FFmpeg when it is installed."""

import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from niche_lab import analyze
from niche_lab.evidence import load_collected, summarize
from niche_lab.video_sample import BlockedError
from tests.test_pipeline import CONCEPT, vid, write_scout_fixture

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
VIDEO = "aqz-KE-bpKQ"


def make_clip(path):
    """9 s: three 3 s color shots; a 4 s tone, then silence."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=320x180:d=3:r=25",
         "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=3:r=25",
         "-f", "lavfi", "-i", "color=c=green:s=320x180:d=3:r=25",
         "-f", "lavfi", "-i", "sine=f=440:d=4",
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=5",
         "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v];[3][4]concat=n=2:v=0:a=1[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-c:a", "aac", str(path)],
        check=True, timeout=60,
    )


class FakeDownloader:
    def __init__(self, clip):
        self.clip, self.seen, self.cmds = clip, [], []

    def __call__(self, cmd, **kwargs):
        self.cmds.append(cmd)
        target = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
        shutil.copy(self.clip, target)
        self.seen.append(target)
        return subprocess.CompletedProcess(cmd, 0, str(target), "")


def notes_response(quality=9):
    block = SimpleNamespace(type="tool_use", name="submit_notes", input={
        "hook": "h", "visuals": "flat color cards", "audio": "tone then silence", "structure": "s", "weakness": "w",
        "footage_types": ["2D animation"], "effort": "low", "quality": quality, "confidence": "medium"})
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return SimpleNamespace(content=[block], stop_reason="tool_use", usage=usage, model="claude-opus-5-5")


class FakeClaude:
    def __init__(self):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return notes_response()


class ParseTests(unittest.TestCase):
    def test_parse_audio_handles_silence_to_the_end(self):
        log = "silence_start: 1\nsilence_end: 2 | silence_duration: 1\nsilence_start: 8\n    I:         -16.0 LUFS\n    LRA:   5.0 LU"
        r = analyze.parse_audio(log, 10)
        self.assertEqual(r["silence_share"], 0.3)  # 1 s + 2 s running to the end
        self.assertEqual(r["integrated_lufs"], -16.0)
        self.assertEqual(r["silent_gaps"], 2)

    def test_parse_cuts(self):
        self.assertEqual(analyze.parse_cuts("x pts_time:3 y\nz pts_time:6.52 q"), [3.0, 6.52])

    def test_blocked_download_raises(self):
        def blocked(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 1, "", "ERROR: Sign in to confirm you're not a bot")
        with tempfile.TemporaryDirectory() as d, self.assertRaises(BlockedError):
            analyze.download("https://www.youtube.com/watch?v=" + VIDEO, d, audio=True, runner=blocked)

    def test_forbidden_stops_with_runtime_hint(self):
        def forbidden(cmd, **kw):
            return subprocess.CompletedProcess(
                cmd, 1, "", "WARNING: No supported JavaScript runtime could be found\nERROR: unable to download video data: HTTP Error 403: Forbidden")
        with tempfile.TemporaryDirectory() as d, self.assertRaises(BlockedError) as caught:
            analyze.download("https://www.youtube.com/watch?v=" + VIDEO, d, audio=True, runner=forbidden)
        self.assertIn("Deno", str(caught.exception))

    def test_audio_download_merges(self):
        seen = []

        def ok(cmd, **kw):
            seen.append(cmd)
            Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"x")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as d:
            analyze.download("https://www.youtube.com/watch?v=" + VIDEO, d, audio=True, runner=ok)
        self.assertIn("+ba", seen[0][seen[0].index("-f") + 1])
        self.assertIn("--merge-output-format", seen[0])
        self.assertNotIn("--cookies", seen[0])

    def test_requires_basis(self):
        with self.assertRaises(ValueError):
            analyze.analyze_video(VIDEO, "never", "  ")


@unittest.skipUnless(HAS_FFMPEG, "FFmpeg not installed")
class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.clip = Path(cls.tmp.name, "clip.mp4")
        make_clip(cls.clip)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_analyze_deletes_media_and_keeps_summary(self):
        fake, claude = FakeDownloader(self.clip), FakeClaude()
        with tempfile.TemporaryDirectory() as d:
            r = analyze.analyze_video(VIDEO, d, "test basis", frames=3, do_describe=True, client=claude, runner=fake)
            saved = json.loads(Path(d, VIDEO + ".json").read_text(encoding="utf-8"))
            left = [p.name for p in Path(d).iterdir()]
        self.assertTrue(r["media_deleted"])
        self.assertFalse(fake.seen[0].exists())
        self.assertFalse(fake.seen[0].parent.exists())  # the whole temporary folder, frames included
        self.assertEqual(left, [VIDEO + ".json"])  # only the summary stays
        m = saved["measurements"]
        self.assertEqual(m["scene_cuts"], 2)
        self.assertEqual(m["median_shot_seconds"], 3.0)
        self.assertAlmostEqual(m["silence_share"], 0.56, places=1)
        self.assertEqual(saved["rights_basis"], "test basis")
        notes = saved["ai_notes"]["notes"]
        self.assertEqual(notes["quality"], 5)  # clamped
        self.assertIn("AI draft", notes["source"])
        images = [b for b in claude.calls[0]["messages"][0]["content"] if b["type"] == "image"]
        self.assertEqual(len(images), 3)
        self.assertEqual(claude.calls[0]["fallbacks"], "default")

    def test_transcribe_with_local_model(self):
        class Model:
            def __init__(self, *a, **kw):
                pass

            def transcribe(self, path, **kw):
                segs = [SimpleNamespace(text=" Today we simulate a city.", start=0.0, end=3.0)]
                return iter(segs), SimpleNamespace(language="en")
        fake = types.ModuleType("faster_whisper")
        fake.WhisperModel = Model
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {"faster_whisper": fake}):
            r = analyze.analyze_video(VIDEO, d, "basis", do_transcribe=True, runner=FakeDownloader(self.clip),
                                      stt_routes=("whisper",))
        self.assertEqual(r["transcript"]["words"], 5)
        self.assertTrue(r["transcript"]["route"].startswith("whisper"))
        self.assertEqual(r["transcript"]["words_per_spoken_minute"], 100)

    def test_run_is_resumable_and_stops_when_blocked(self):
        calls = []

        def flaky(cmd, **kw):
            calls.append(cmd)
            if len(calls) == 2:
                return subprocess.CompletedProcess(cmd, 1, "", "HTTP Error 429: Too Many Requests")
            return FakeDownloader(self.clip)(cmd)
        with tempfile.TemporaryDirectory() as d:
            ids = [vid(i) for i in range(3)]
            s = analyze.run(ids, d, "basis", pause=0, log=lambda *_: None, runner=flaky)
            self.assertEqual(s["analyzed"], [ids[0]])
            self.assertEqual(len(s["failed"]), 1)
            self.assertEqual(len(calls), 2)  # the third video was never attempted
            again = analyze.run(ids[:1], d, "basis", pause=0, log=lambda *_: None, runner=flaky)
            self.assertEqual(again["skipped_already_done"], [ids[0]])

    def test_chat_frames_wait_for_notes_then_get_deleted(self):
        notes = {"hook": "Opens on a meadow", "visuals": "3D animation", "audio": "music only, judged from numbers",
                 "structure": "short story", "weakness": "slow open", "footage_types": ["3D animation"],
                 "effort": "high", "quality": 9, "confidence": "medium"}
        with tempfile.TemporaryDirectory() as d:
            caps = Path(d, "transcripts")
            caps.mkdir()
            (caps / f"{VIDEO}.json").write_text(json.dumps(
                {"language": "en", "segments": [{"text": "Welcome back", "start": 0, "duration": 1}]}), encoding="utf-8")
            out = Path(d, "analysis")
            fake = FakeDownloader(self.clip)
            r = analyze.analyze_video(VIDEO, out, "basis", frames=3, chat_frames=True, captions=caps, runner=fake,
                                      do_transcribe=True, stt_routes=("exports",))
            self.assertTrue(r["media_deleted"])
            self.assertFalse(fake.seen[0].parent.exists())
            self.assertEqual(r["transcript"]["words"], 2)
            self.assertTrue(r["transcript"]["route"].startswith("exports"))
            waiting = analyze.pending(out)
            self.assertEqual([w["video"] for w in waiting], [VIDEO])
            self.assertEqual(len(waiting[0]["frames"]), 3)
            self.assertTrue(all(Path(f).is_file() for f in waiting[0]["frames"]))
            manifest = json.loads(Path(waiting[0]["folder"], "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["context"]["transcript_opening"], "Welcome back")
            with self.assertRaises(ValueError):
                analyze.save_notes(out, VIDEO, {**notes, "effort": "huge"})
            self.assertEqual(len(analyze.pending(out)), 1)  # bad notes keep the stills
            saved = analyze.save_notes(out, VIDEO, notes)
            self.assertEqual(saved["ai_notes"]["notes"]["quality"], 5)
            self.assertIn("Claude Code chat", saved["ai_notes"]["notes"]["source"])
            self.assertTrue(saved["chat_frames"]["stills_deleted"])
            self.assertEqual(analyze.pending(out), [])
            self.assertEqual(sorted(p.name for p in out.iterdir()), [VIDEO + ".json", "pending-frames"])
            self.assertEqual(list(Path(out, "pending-frames").iterdir()), [])
        with self.assertRaises(ValueError):
            analyze.analyze_video(VIDEO, "never", "basis", do_describe=True, chat_frames=True, runner=fake)

    def test_analysis_reaches_the_evidence_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            write_scout_fixture(d)
            picks = analyze.from_scout(d, per_concept=1)
            self.assertEqual(picks[0]["concept_id"], CONCEPT)
            analyze.run(picks, Path(d, "analysis"), "basis", pause=0, log=lambda *_: None, runner=FakeDownloader(self.clip))
            b = load_collected(d)[CONCEPT]
        self.assertEqual(b["video_analyses"][0]["measurements"]["scene_cuts"], 2)
        self.assertIn("1 video analyses", summarize(b))


if __name__ == "__main__":
    unittest.main()

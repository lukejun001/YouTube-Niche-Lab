import unittest, tempfile, subprocess
from pathlib import Path
from unittest.mock import patch
from niche_lab.video_sample import canonical_video, sample_video, DownloadError


class VideoSampleTests(unittest.TestCase):
    def test_urls(self):
        self.assertEqual(canonical_video("aqz-KE-bpKQ"), "https://www.youtube.com/watch?v=aqz-KE-bpKQ")
        self.assertEqual(canonical_video("https://youtu.be/aqz-KE-bpKQ?t=1"), canonical_video("aqz-KE-bpKQ"))
        for url in (
            "https://example.com/watch?v=aqz-KE-bpKQ",
            "https://www.youtube.com.evil.example/watch?v=aqz-KE-bpKQ",
            "https://www.youtube.com/watch?v=bad",
            "https://www.youtube.com/playlist?list=x",
        ):
            with self.assertRaises(ValueError):
                canonical_video(url)

    def test_requires_basis(self):
        with self.assertRaises(ValueError):
            sample_video("aqz-KE-bpKQ", "never-created")

    def test_failed_download(self):
        with tempfile.TemporaryDirectory() as d:

            def fail(cmd, **kwargs):
                return subprocess.CompletedProcess(cmd, 1, "", "blocked")

            with self.assertRaises(DownloadError):
                sample_video("aqz-KE-bpKQ", Path(d) / "out", basis="test", runner=fail)

    def test_temporary_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            seen = []

            def fake(cmd, **kwargs):
                f = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
                f.write_bytes(b"fixture")
                seen.append(f)
                return subprocess.CompletedProcess(cmd, 0, str(f), "")

            def frames(media, out, count):
                out.mkdir()
                return {"frames": []}

            with patch("niche_lab.video_sample.extract", frames):
                result = sample_video("aqz-KE-bpKQ", Path(d) / "out", basis="mock", runner=fake)
            self.assertFalse(seen[0].exists())
            self.assertFalse(result["media_retained"])

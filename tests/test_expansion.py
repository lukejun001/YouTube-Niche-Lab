import unittest, tempfile
from pathlib import Path
from niche_lab.market import Market
from niche_lab.transcripts import Ledger, collect, normalize


class ExpansionTests(unittest.TestCase):
    def test_history_pagination(self):
        cid = "UC" + "x" * 22

        def fake(u, p):
            if u.endswith("/channels"):
                return {"items": [{"id": cid, "contentDetails": {"relatedPlaylists": {"uploads": "playlist"}}}]}
            if u.endswith("/playlistItems"):
                return (
                    {
                        "items": [
                            {"contentDetails": {"videoId": "aaaaaaaaaaa" if not p.get("pageToken") else "bbbbbbbbbbb"}}
                        ],
                        "nextPageToken": "p",
                    }
                    if not p.get("pageToken")
                    else {"items": [{"contentDetails": {"videoId": "bbbbbbbbbbb"}}]}
                )
            return {"items": [{"id": v} for v in p["id"].split(",")]}

        m = Market("fake", fake)
        r = m.channel_history([cid], 2)
        self.assertEqual(len(r["videos"]), 2)
        self.assertFalse(r["channels"][0]["sample_truncated"])
        self.assertEqual(m.units, 4)

    def test_comments(self):
        def fake(u, p):
            return {
                "items": [
                    {
                        "snippet": {
                            "topLevelComment": {
                                "snippet": {"textDisplay": "hello", "authorDisplayName": "not retained"}
                            },
                            "totalReplyCount": 2,
                        }
                    }
                ]
            }

        m = Market("fake", fake)
        r = m.comments("aaaaaaaaaaa")
        self.assertEqual(r["comments"], [{"textDisplay": "hello", "reply_count": 2}])

    def test_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "db"
            with Ledger(path) as l:
                self.assertTrue(all(l.reserve("fta", 100) for _ in range(20)))
                with Ledger(path) as other:
                    self.assertFalse(other.reserve("fta", 101))
                self.assertTrue(l.reserve("fta", 3701))
                l.block("apitc", 5000)
                self.assertFalse(l.reserve("apitc", 4000))

    def test_fallback(self):
        with tempfile.TemporaryDirectory() as d, Ledger(Path(d) / "db") as l:

            def fake(url, params, h):
                if "freetranscriptapi" in url:
                    return 429, {}, {}
                return 200, {}, {"transcript": "[0:00] hello"}

            r = collect(l, ["aaaaaaaaaaa"], transport=fake)
            self.assertEqual(r[0]["provider"], "apitc")
            self.assertEqual(l.pending(20), [])
            self.assertEqual(collect(l, ["aaaaaaaaaaa"], transport=fake), [])

    def test_normalize(self):
        self.assertIsNone(normalize({"transcript": [{"text": "a", "start": -1, "duration": 1}]}))
        self.assertEqual(
            normalize({"data": {"transcript": [{"text": "a", "start": 0, "duration": 1}]}})["segments"][0]["text"], "a"
        )

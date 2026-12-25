import unittest

from niche_lab.market import Market
from niche_lab.sources import SourceError


class HistoryBudgetTests(unittest.TestCase):
    def setUp(self):
        self.ids = ["UC" + letter * 22 for letter in "ab"]
        self.calls = []

    def transport(self, url, params):
        endpoint = url.rsplit("/", 1)[1]
        self.calls.append((endpoint, params.get("playlistId")))
        if endpoint == "channels":
            return {"items": [
                {"id": cid, "contentDetails": {"relatedPlaylists": {"uploads": cid}}}
                for cid in params["id"].split(",")
            ]}
        if endpoint == "playlistItems":
            page = int(params.get("pageToken", 0))
            prefix = params["playlistId"][-1]
            return {"items": [
                {"contentDetails": {"videoId": f"{prefix}{page:08d}{i:02d}"}}
                for i in range(50)
            ], "nextPageToken": str(page + 1)}
        self.assertEqual(endpoint, "videos")
        return {"items": [{"id": vid} for vid in params["id"].split(",")]}

    def test_reserves_video_requests_and_shares_pages(self):
        result = Market("fake", self.transport, unit_budget=5).channel_history(self.ids, 4)
        self.assertEqual(len(result["videos"]), 100)
        self.assertEqual([cid for op, cid in self.calls if op == "playlistItems"], self.ids)
        self.assertEqual(len(self.calls), 5)
        self.assertTrue(all(c["sample_truncated"] for c in result["channels"]))
        self.assertTrue(result["budget_limited"])

    def test_insufficient_budget_for_first_page(self):
        result = Market("fake", self.transport, unit_budget=2).channel_history(self.ids)
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(result["budget_limited"])
        self.assertTrue(all(c["sample_truncated"] for c in result["channels"]))

    def test_short_pages_share_a_video_batch(self):
        def short(url, params):
            response = self.transport(url, params)
            if url.endswith("/playlistItems"):
                return {"items": response["items"][:1]}
            return response

        result = Market("fake", short, unit_budget=5).channel_history(self.ids)
        self.assertEqual(result["units"], 4)
        self.assertEqual(len(result["videos"]), 2)
        self.assertFalse(result["budget_limited"])
        self.assertFalse(any(c["sample_truncated"] for c in result["channels"]))

    def test_page_limit_is_distinct_from_budget_limit(self):
        result = Market("fake", self.transport, unit_budget=3).channel_history(self.ids[:1], 1)
        self.assertFalse(result["budget_limited"])
        self.assertTrue(result["channels"][0]["sample_truncated"])

    def test_failed_page_keeps_prior_evidence(self):
        def fail(url, params):
            if params.get("pageToken"):
                raise SourceError("HTTP 503")
            return self.transport(url, params)

        result = Market("fake", fail, unit_budget=5).channel_history(self.ids[:1])
        self.assertEqual(len(result["videos"]), 50)
        self.assertTrue(result["channels"][0]["sample_truncated"])
        self.assertEqual(result["errors"], [{"channel": self.ids[0], "error": "HTTP 503"}])
